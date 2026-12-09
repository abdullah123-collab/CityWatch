"""
Citizen Portal Router

Routes:
  GET  /                      → Landing page (departments shown if DB enabled)
  GET  /login                 → Citizen login form
  POST /login                 → Process login
  GET  /register              → Citizen registration form
  POST /register              → Process registration
  GET  /dashboard             → Citizen dashboard (requires login)
  GET  /complaints            → Complaint history listing
  GET  /complaints/new        → New complaint form
  POST /complaints/new        → Submit complaint
  GET  /complaints/{id}       → Complaint detail view
  POST /complaints/{id}/feedback → Submit feedback
  GET  /complaints/{id}/attachments/{att_id} → Download attachment
  GET  /profile               → Citizen profile
  POST /logout                → Log out
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import (
    APIRouter, File, Form, Request, Response,
    UploadFile, status,
)
from fastapi.responses import (
    HTMLResponse, RedirectResponse, StreamingResponse,
)
from app.core.config import settings
from app.core.security import (
    create_session_cookie,
    get_current_user,
)
from app.core.templates import templates

logger = logging.getLogger(__name__)

router = APIRouter(tags=["citizen"])

# ── Helpers ────────────────────────────────────────────────────────────────────

def _set_session(response: Response, user: dict) -> None:
    token = create_session_cookie(user)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.environment.lower() not in {"development", "test"},
    )


def _clear_session(response: Response) -> None:
    response.delete_cookie(key=settings.session_cookie_name, secure=settings.environment.lower() not in {"development", "test"})


def _flash(request: Request, message: str, category: str = "error") -> None:
    """Store a flash message in the request state (available in templates)."""
    if not hasattr(request.state, "flash"):
        request.state.flash = []
    request.state.flash.append({"message": message, "category": category})


def _get_flash(request: Request) -> list:
    return getattr(request.state, "flash", [])


def _redirect_with_error(url: str, error: str) -> RedirectResponse:
    """Redirect with error in query string."""
    from urllib.parse import urlencode, quote
    return RedirectResponse(
        f"{url}?error={quote(error)}", status_code=status.HTTP_303_SEE_OTHER
    )


def _validate_location(form_data: dict) -> dict:
    area = form_data.get("areaName", "").strip()
    city = form_data.get("city", "").strip()
    district = form_data.get("district", "").strip()
    pincode = form_data.get("pincode", "").strip()

    errors = []
    if not area:
        errors.append("Area / locality is required.")
    elif len(area) > 50:
        errors.append("Area / locality must not exceed 50 characters.")
    if not city:
        errors.append("City is required.")
    elif len(city) > 30:
        errors.append("City must not exceed 30 characters.")
    if not district:
        errors.append("District is required.")
    elif len(district) > 30:
        errors.append("District must not exceed 30 characters.")
    if not re.match(r"^[A-Za-z0-9\-]{3,10}$", pincode):
        errors.append("A valid postal code (3–10 alphanumeric characters) is required.")

    if errors:
        raise ValueError(" ".join(errors))

    return {
        "areaName": area,
        "city": city,
        "district": district,
        "pincode": pincode[:10],
    }


def _save_upload(file: UploadFile) -> dict:
    """Validate an upload and return its bytes for transactional SQL storage."""
    try:
        max_size = min(settings.max_upload_size_bytes, 5 * 1024 * 1024)
        contents = file.file.read(max_size + 1)
        if len(contents) > max_size:
            raise ValueError("The attachment exceeds the permitted file size.")

        filename = Path(file.filename or "upload").name
        if not filename or len(filename) > 50:
            raise ValueError("Attachment filenames must be 50 characters or fewer.")
        extension = Path(filename).suffix.lower()
        signatures = {
            ".pdf": contents.startswith(b"%PDF-"),
            ".jpg": contents.startswith(b"\xff\xd8\xff"),
            ".jpeg": contents.startswith(b"\xff\xd8\xff"),
            ".png": contents.startswith(b"\x89PNG\r\n\x1a\n"),
            ".webp": contents.startswith(b"RIFF") and contents[8:12] == b"WEBP",
        }
        if extension not in signatures or not signatures[extension]:
            raise ValueError("Attachments must be valid PDF, JPEG, PNG, or WEBP files.")

        return {
            "file_name": filename,
            "file_data": contents,
            "mime_type": {
                ".pdf": "application/pdf",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
            }[extension],
            "file_size": len(contents),
        }
    except ValueError:
        raise
    except OSError as exc:
        logger.error("Failed to read upload: %s", exc)
        raise ValueError("The attachment could not be read.") from exc


def _get_departments() -> tuple[list[dict], str | None]:
    """Return the available department list and any user-safe load error."""
    if not settings.db_enabled:
        if getattr(settings, "demo_mode", True):
            from app.core.demo_accounts import get_demo_departments
            return get_demo_departments(), None
        return [], "Department information is unavailable until the database is connected."
    try:
        from app.repositories import admin_repository as ar
        return ar.get_all_departments(), None
    except Exception:
        logger.exception("Could not fetch departments.")
        return [], "Departments could not be loaded. Please try again later."


# ── Landing page ───────────────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    user = get_current_user(request)
    if user and user.get("role_name") == "Citizen":
        return RedirectResponse("/dashboard", status_code=303)
    departments, department_error = _get_departments()
    return templates.TemplateResponse(
        "citizen/landing.html",
        {
            "request": request,
            "user": user,
            "departments": departments,
            "department_error": department_error,
            "error": request.query_params.get("error"),
        },
    )


# ── Auth: Login ────────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    user = get_current_user(request)
    if user and user.get("role_name") == "Citizen":
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse(
        "citizen/login.html",
        {
            "request": request,
            "error": request.query_params.get("error"),
            "success": request.query_params.get("success"),
            "db_enabled": settings.db_enabled,
        },
    )


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    from urllib.parse import quote

    if settings.db_enabled:
        try:
            from app.repositories import auth_repository as ar
            user = ar.login_citizen(email.strip().lower(), password)
            if not user:
                return RedirectResponse(
                    f"/login?error={quote('Invalid email or password.')}",
                    status_code=303,
                )
            response = RedirectResponse("/dashboard", status_code=303)
            _set_session(response, user)
            return response
        except ValueError as exc:
            return RedirectResponse(
                f"/login?error={quote('An error occurred. Please try again.')}",
                status_code=303,
            )
        except Exception as exc:
            logger.exception("Login error: %s", exc)
            return RedirectResponse(
                f"/login?error={quote('An error occurred. Please try again.')}",
                status_code=303,
            )
    else:
        # Offline demo mode
        if getattr(settings, "demo_mode", True):
            from app.core.demo_accounts import authenticate_demo_citizen
            user = authenticate_demo_citizen(email.strip().lower(), password)
            if not user:
                return RedirectResponse(
                    f"/login?error={quote('Invalid email or password.')}",
                    status_code=303,
                )
            response = RedirectResponse("/dashboard", status_code=303)
            _set_session(response, user)
            return response
        else:
            return RedirectResponse(
                f"/login?error={quote('Database not yet connected and demo mode is disabled.')}",
                status_code=303,
            )


# ── Auth: Register ─────────────────────────────────────────────────────────────

def _set_reg_form_data(response: Response, form_data: dict[str, Any]) -> None:
    safe_data = {
        "full_name": str(form_data.get("full_name", "")),
        "email": str(form_data.get("email", "")),
        "phone": str(form_data.get("phone", "")),
        "address": str(form_data.get("address", "")),
    }
    try:
        encoded = base64.urlsafe_b64encode(json.dumps(safe_data).encode("utf-8")).decode("utf-8")
        response.set_cookie(
            "citywatch_reg_form",
            encoded,
            max_age=300,
            httponly=True,
            samesite="lax",
        )
    except Exception as exc:
        logger.warning("Failed to encode reg_form cookie: %s", exc)


def _registration_error_response(
    error_msg: str,
    form_data: dict[str, Any],
) -> Response:
    response = RedirectResponse(
        f"/register?error={quote(error_msg)}",
        status_code=303,
    )
    _set_reg_form_data(response, form_data)
    return response


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    user = get_current_user(request)
    if user and user.get("role_name") == "Citizen":
        return RedirectResponse("/dashboard", status_code=303)

    form_data: dict[str, str] = {}
    reg_cookie = request.cookies.get("citywatch_reg_form")
    if reg_cookie:
        try:
            raw = base64.urlsafe_b64decode(reg_cookie.encode("utf-8")).decode("utf-8")
            form_data = json.loads(raw)
        except Exception:
            form_data = {}

    response = templates.TemplateResponse(
        "citizen/register.html",
        {
            "request": request,
            "error": request.query_params.get("error"),
            "form_data": form_data,
            "db_enabled": settings.db_enabled,
        },
    )
    if reg_cookie:
        response.delete_cookie("citywatch_reg_form")
    return response


@router.post("/register")
async def register_submit(
    request: Request,
    full_name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    address: str = Form(""),
    password: str = Form(""),
    confirm_password: str = Form(""),
):
    form_data = {
        "full_name": full_name.strip(),
        "email": email.strip(),
        "phone": phone.strip(),
        "address": address.strip(),
    }

    # 1. Required field validations
    if not form_data["full_name"]:
        return _registration_error_response(
            "Full name is required.",
            form_data,
        )
    if len(form_data["full_name"]) > 50:
        return _registration_error_response(
            "Full name must not exceed 50 characters.",
            form_data,
        )
    if not form_data["email"]:
        return _registration_error_response(
            "Email address is required.",
            form_data,
        )
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", form_data["email"]):
        return _registration_error_response(
            "Please enter a valid email address.",
            form_data,
        )
    if len(form_data["email"]) > 254:
        return _registration_error_response(
            "Email must not exceed 254 characters.",
            form_data,
        )
    if len(form_data["address"]) > 255:
        return _registration_error_response(
            "Address must not exceed 255 characters.",
            form_data,
        )
    if not form_data["phone"]:
        return _registration_error_response(
            "Phone number is required.",
            form_data,
        )
    if not re.fullmatch(r"03\d{9}", form_data["phone"]):
        return _registration_error_response(
            "Enter a valid Pakistani mobile number in 03XXXXXXXXX format.",
            form_data,
        )
    if not password:
        return _registration_error_response(
            "Password is required.",
            form_data,
        )
    if password != confirm_password:
        return _registration_error_response(
            "Passwords do not match.",
            form_data,
        )
    if len(password) < 8:
        return _registration_error_response(
            "Password must be at least 8 characters.",
            form_data,
        )

    # 2. Database connectivity gate check
    if not settings.db_enabled:
        return _registration_error_response(
            "Database not yet connected. Registration requires SQL Server access.",
            form_data,
        )

    # 3. Registration process with pre-check and atomic database insertion
    clean_email = form_data["email"].lower()
    try:
        from app.repositories import auth_repository as ar

        # Check email uniqueness before registration
        if ar.is_email_registered(clean_email):
            return _registration_error_response(
                "This email is already registered. Please use another email or log in.",
                form_data,
            )

        user = ar.register_citizen(
            full_name=form_data["full_name"],
            email=clean_email,
            phone=form_data["phone"],
            address=form_data["address"] or None,
            password=password,
        )
        response = RedirectResponse("/dashboard", status_code=303)
        _set_session(response, user)
        response.delete_cookie("citywatch_reg_form")
        return response
    except Exception as exc:
        err_str = str(exc)
        exc_type = type(exc).__name__
        logger.error("Registration error (%s): %s", exc_type, exc)

        # Duplicate email handling (concurrent race condition or unique constraint 2601/2627)
        if "2601" in err_str or "2627" in err_str or "unique" in err_str.lower() or "duplicate" in err_str.lower():
            return _registration_error_response(
                "This email is already registered. Please use another email or log in.",
                form_data,
            )

        # Database connection failures or blocked connection
        if "DatabaseNotEnabled" in exc_type or "OperationalError" in exc_type or "InterfaceError" in exc_type or "08001" in err_str:
            return _registration_error_response(
                "Database unavailable. Please try again later.",
                form_data,
            )

        if isinstance(exc, ValueError):
            return _registration_error_response(
                str(exc),
                form_data,
            )

        # Unexpected server errors - never expose internal technical errors to citizens
        return _registration_error_response(
            "An unexpected error occurred. Please try again later.",
            form_data,
        )


# ── Logout ─────────────────────────────────────────────────────────────────────

@router.post("/logout")
async def logout(request: Request):
    response = RedirectResponse("/login?success=Signed+out+successfully.", status_code=303)
    _clear_session(response)
    return response


# ── Dashboard ──────────────────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    complaints = []
    db_error = None
    if settings.db_enabled:
        try:
            from app.repositories import complaint_repository as cr
            complaints = cr.get_complaints_for_citizen(user["citizen_id"])
        except Exception as exc:
            logger.error("Dashboard load error: %s", exc)
            db_error = "Database unavailable. Please try again later."

    total = len(complaints)
    pending = sum(1 for c in complaints if c["status"] == "Pending")
    in_progress = sum(1 for c in complaints if c["status"] == "In Progress")
    resolved = sum(1 for c in complaints if c["status"] == "Resolved")

    return templates.TemplateResponse(
        "citizen/dashboard.html",
        {
            "request": request,
            "user": user,
            "complaints": complaints[:5],
            "stats": {
                "total": total,
                "pending": pending,
                "in_progress": in_progress,
                "resolved": resolved,
            },
            "db_enabled": settings.db_enabled,
            "db_error": db_error,
        },
    )


# ── Complaint History ──────────────────────────────────────────────────────────

@router.get("/complaints", response_class=HTMLResponse)
async def complaint_history(
    request: Request,
    search: str = "",
    status_filter: str = "",
    priority: str = "",
    sort: str = "newest",
):
    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    complaints = []
    db_error = None
    if settings.db_enabled:
        try:
            from app.repositories import complaint_repository as cr
            complaints = cr.get_complaints_for_citizen(
                user["citizen_id"],
                search=search or None,
                status=status_filter or None,
                priority=priority or None,
                sort=sort,
            )
        except Exception as exc:
            logger.error("Complaint history error: %s", exc)
            db_error = "Database unavailable. Please try again later."

    return templates.TemplateResponse(
        "citizen/complaint_history.html",
        {
            "request": request,
            "user": user,
            "complaints": complaints,
            "filters": {
                "search": search,
                "status": status_filter,
                "priority": priority,
                "sort": sort,
            },
            "db_enabled": settings.db_enabled,
            "db_error": db_error,
        },
    )


# ── New Complaint Form ─────────────────────────────────────────────────────────

@router.get("/complaints/new", response_class=HTMLResponse)
async def new_complaint_form(request: Request):
    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    departments, department_error = _get_departments()
    return templates.TemplateResponse(
        "citizen/new_complaint.html",
        {
            "request": request,
            "user": user,
            "departments": departments,
            "department_error": department_error,
            "error": request.query_params.get("error"),
            "db_enabled": settings.db_enabled,
        },
    )


@router.post("/complaints/new")
async def new_complaint_submit(
    request: Request,
    dept_id: int = Form(...),
    title: str = Form(...),
    description: str = Form(...),
    category: str = Form(""),
    priority: str = Form("Medium"),
    area_name: str = Form(""),
    city: str = Form(""),
    district: str = Form(""),
    pincode: str = Form(""),
    attachments: list[UploadFile] = File(default=[]),
):
    from urllib.parse import quote

    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    if not settings.db_enabled:
        return RedirectResponse(
            f"/complaints/new?error={quote('Database not yet connected. Cannot submit complaints.')}",
            status_code=303,
        )

    # Validate location
    try:
        location = _validate_location({
            "areaName": area_name,
            "city": city,
            "district": district,
            "pincode": pincode,
        })
    except ValueError as exc:
        return RedirectResponse(
            f"/complaints/new?error={quote(str(exc))}",
            status_code=303,
        )

    # Validate inputs
    if not title.strip():
        return RedirectResponse(
            f"/complaints/new?error={quote('Complaint title is required.')}",
            status_code=303,
        )
    if len(title.strip()) > 50:
        return RedirectResponse(
            f"/complaints/new?error={quote('Complaint title must not exceed 50 characters.')}",
            status_code=303,
        )
    if not description.strip():
        return RedirectResponse(
            f"/complaints/new?error={quote('Description is required.')}",
            status_code=303,
        )
    # Read file uploads into memory; the repository persists them with the complaint.
    saved_files = []
    if len(attachments) > 5:
        return RedirectResponse(
            f"/complaints/new?error={quote('You can upload no more than five attachments.')}",
            status_code=303,
        )
    if attachments:
        for upload in attachments:
            if upload.filename:
                try:
                    saved_files.append(_save_upload(upload))
                except ValueError as exc:
                    return RedirectResponse(
                        f"/complaints/new?error={quote(str(exc))}",
                        status_code=303,
                    )

    try:
        from app.repositories import complaint_repository as cr
        result = cr.create_complaint(
            citizen_id=user["citizen_id"],
            dept_id=dept_id,
            title=title.strip(),
            description=description.strip(),
            category=category.strip(),
            priority=priority,
            location=location,
            attachments=saved_files,
        )
        return RedirectResponse(
            f"/complaints/{result['complaint_id']}",
            status_code=303,
        )
    except ValueError as exc:
        return RedirectResponse(
            f"/complaints/new?error={quote(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        logger.exception("Complaint submit error: %s", exc)
        return RedirectResponse(
            f"/complaints/new?error={quote('An error occurred while submitting your complaint.')}",
            status_code=303,
        )


# ── Complaint Detail ───────────────────────────────────────────────────────────

@router.get("/complaints/{complaint_id}", response_class=HTMLResponse)
async def complaint_detail(request: Request, complaint_id: int):
    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    if not settings.db_enabled:
        return templates.TemplateResponse(
            "citizen/complaint_detail.html",
            {
                "request": request,
                "user": user,
                "complaint": None,
                "history": [],
                "attachments": [],
                "feedback": [],
                "db_enabled": False,
                "error": "Database not yet connected.",
            },
        )

    try:
        from app.repositories import complaint_repository as cr
        data = cr.get_complaint_details(complaint_id, user)
    except PermissionError as exc:
        return RedirectResponse(f"/dashboard?error={quote('You are not authorized to view that complaint.')}", status_code=303)
    except ValueError as exc:
        return RedirectResponse(f"/complaints?error={quote('The requested complaint was not found.')}", status_code=303)
    except Exception as exc:
        logger.error("Complaint detail error: %s", exc)
        return templates.TemplateResponse(
            "citizen/complaint_detail.html",
            {
                "request": request,
                "user": user,
                "complaint": None,
                "history": [],
                "attachments": [],
                "feedback": [],
                "db_enabled": True,
                "error": "The complaint could not be loaded. Please try again.",
            },
        )

    return templates.TemplateResponse(
        "citizen/complaint_detail.html",
        {
            "request": request,
            "user": user,
            "complaint": data["complaint"],
            "history": data["history"],
            "attachments": data["attachments"],
            "feedback": data["feedback"],
            "csrf_cookie_name": settings.csrf_cookie_name,
            "db_enabled": settings.db_enabled,
            "error": request.query_params.get("error"),
            "success": request.query_params.get("success"),
        },
    )


# ── Feedback Submit ────────────────────────────────────────────────────────────

@router.post("/complaints/{complaint_id}/feedback")
async def submit_feedback(
    request: Request,
    complaint_id: int,
    rating: int = Form(...),
    comments: str = Form(""),
):
    from urllib.parse import quote

    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)

    if not settings.db_enabled:
        return RedirectResponse(
            f"/complaints/{complaint_id}?error={quote('Database not connected.')}",
            status_code=303,
        )

    try:
        from app.repositories import complaint_repository as cr
        cr.add_feedback(complaint_id, user["citizen_id"], rating, comments.strip() or None)
        return RedirectResponse(
            f"/complaints/{complaint_id}?success={quote('Thank you for your feedback!')}",
            status_code=303,
        )
    except ValueError as exc:
        return RedirectResponse(
            f"/complaints/{complaint_id}?error={quote(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        logger.exception("Feedback submission error: %s", exc)
        return RedirectResponse(
            f"/complaints/{complaint_id}?error={quote('Feedback could not be submitted. Please try again.')}",
            status_code=303,
        )


# ── Attachment Download ────────────────────────────────────────────────────────

@router.get("/complaints/{complaint_id}/attachments/{attachment_id}")
async def download_attachment(request: Request, complaint_id: int, attachment_id: int):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if not settings.db_enabled:
        return HTMLResponse("Database not connected.", status_code=503)

    try:
        from app.repositories import complaint_repository as cr
        meta = cr.get_attachment_meta(complaint_id, attachment_id, user)
        if not meta:
            return HTMLResponse("Attachment not found.", status_code=404)

        file_data = meta.get("file_data")
        if not file_data:
            return HTMLResponse("Attachment content is not available in SQL.", status_code=404)

        return StreamingResponse(
            io.BytesIO(file_data),
            media_type=meta.get("mime_type") or "application/octet-stream",
            headers={
                "Content-Disposition": (
                    "attachment; filename*=UTF-8''"
                    + quote(meta["file_name"], safe="")
                ),
                "X-Content-Type-Options": "nosniff",
            },
        )
    except Exception as exc:
        logger.error("Attachment download error: %s", exc)
        return HTMLResponse("Could not retrieve attachment.", status_code=500)


# ── Profile ────────────────────────────────────────────────────────────────────

@router.get("/profile", response_class=HTMLResponse)
async def profile(request: Request):
    user = get_current_user(request)
    if not user or user.get("role_name") != "Citizen":
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(
        "citizen/profile.html",
        {"request": request, "user": user},
    )
