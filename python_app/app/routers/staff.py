"""
Staff Portal Router

All routes require Staff or Admin role session.

Routes (mounted at /staff/):
  GET  /staff/              → Redirect to dashboard
  GET  /staff/login         → Staff login form
  POST /staff/login         → Process staff login
  POST /staff/logout        → Log out
  GET  /staff/dashboard     → Staff dashboard with workload and complaint list
  GET  /staff/complaints    → Filtered complaint list
  GET  /staff/complaints/{id}  → Complaint detail (shows citizen phone)
  POST /staff/complaints/{id}/status  → Update complaint status
  GET  /staff/profile       → Staff profile
"""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from app.core.config import settings
from app.core.security import create_session_cookie, get_current_user
from app.core.templates import templates

logger = logging.getLogger(__name__)

router = APIRouter(tags=["staff"])


# ── Session helpers ────────────────────────────────────────────────────────────

def _set_session(response, user: dict) -> None:
    token = create_session_cookie(user)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.environment.lower() not in {"development", "test"},
    )


def _require_staff(request: Request, allow_password_reset: bool = False):
    """Return user dict or None if not authenticated as staff/admin."""
    user = get_current_user(request)
    if not user:
        return None
    if user.get("role_name") not in ("Staff", "Admin"):
        return None
    if settings.db_enabled and user.get("account_source") == "sql_server":
        try:
            from app.repositories import auth_repository as ar
            account_state = ar.get_staff_account_state(
                user["account_id"], user["staff_id"]
            )
        except Exception as exc:
            logger.exception("Could not verify Staff account state: %s", exc)
            raise HTTPException(
                status_code=503,
                detail="Staff account status could not be verified.",
            ) from exc
        if (
            not account_state
            or not account_state["is_active"]
            or account_state["role_name"] != user.get("role_name")
        ):
            return None
        user["dept_id"] = account_state["dept_id"]
        user["dept_name"] = account_state["dept_name"]
        user["password_reset_required"] = bool(
            account_state["password_reset_required"]
        )
    if (
        user.get("password_reset_required")
        and not allow_password_reset
        and request.url.path != "/staff/change-password"
    ):
        raise HTTPException(
            status_code=303,
            detail="Password change required.",
            headers={"Location": "/staff/change-password"},
        )
    return user


# ── Root redirect ──────────────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse)
async def staff_root(request: Request):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)
    return RedirectResponse("/staff/dashboard", status_code=303)


# ── Login ──────────────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def staff_login_page(request: Request):
    user = get_current_user(request)
    if user and user.get("role_name") in ("Staff", "Admin"):
        return RedirectResponse("/staff/dashboard", status_code=303)

    return templates.TemplateResponse(
        "staff/login.html",
        {
            "request": request,
            "error": request.query_params.get("error"),
            "success": request.query_params.get("success"),
            "db_enabled": settings.db_enabled,
        },
    )


@router.get("/signup", response_class=HTMLResponse)
async def staff_signup_page(request: Request):
    user = get_current_user(request)
    if user and user.get("role_name") in ("Staff", "Admin"):
        return RedirectResponse("/staff/dashboard", status_code=303)

    departments = []
    db_error = None
    if settings.db_enabled:
        try:
            from app.repositories import admin_repository as ar
            departments = ar.get_all_departments()
        except Exception as exc:
            logger.exception("Could not load approved departments for Staff signup.")
            db_error = "Departments could not be loaded. Please try again later."
    else:
        db_error = "Staff registration is unavailable until the database is connected."

    return templates.TemplateResponse(
        "staff/signup.html",
        {
            "request": request,
            "departments": departments,
            "db_error": db_error,
            "error": request.query_params.get("error"),
        },
    )


@router.post("/signup")
async def staff_signup_submit(
    request: Request,
    dept_id: int = Form(...),
    email: str = Form(...),
    password: str = Form(...),
):
    if not settings.db_enabled:
        return RedirectResponse(
            f"/staff/signup?error={quote('Staff registration is unavailable until the database is connected.')}",
            status_code=303,
        )

    try:
        from app.repositories import auth_repository as ar
        ar.register_staff(email=email, password=password, dept_id=dept_id)
        return RedirectResponse(
            f"/staff/login?success={quote('Registration complete. Sign in with your official email and password.')}",
            status_code=303,
        )
    except ValueError as exc:
        return RedirectResponse(
            f"/staff/signup?error={quote(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        message = " ".join(str(item) for item in getattr(exc, "args", ()))
        if "2601" in message or "2627" in message:
            return RedirectResponse(
                f"/staff/signup?error={quote('This email is already registered.')}",
                status_code=303,
            )
        logger.exception("Staff registration failed.")
        return RedirectResponse(
            f"/staff/signup?error={quote('Registration could not be completed. Please try again.')}",
            status_code=303,
        )


@router.post("/login")
async def staff_login_submit(
    request: Request,
    identifier: str = Form(None),
    email: str = Form(None),
    password: str = Form(...),
):
    staff_id_or_email = (identifier or email or "").strip()
    if not staff_id_or_email or not password:
        return RedirectResponse(
            f"/staff/login?error={quote('Enter a valid Staff ID and password.')}",
            status_code=303,
        )

    if settings.db_enabled:
        try:
            from app.repositories import auth_repository as ar
            user = ar.login_staff(staff_id_or_email, password)
            if not user or user.get("role_name") not in ("Staff", "Admin"):
                return RedirectResponse(
                    f"/staff/login?error={quote('Invalid Staff ID or password.')}",
                    status_code=303,
                )
            destination = (
                "/staff/change-password"
                if user.get("password_reset_required")
                else "/staff/dashboard"
            )
            response = RedirectResponse(destination, status_code=303)
            _set_session(response, user)
            return response
        except Exception as exc:
            logger.exception("Staff login DB error: %s", exc)
            return RedirectResponse(
                f"/staff/login?error={quote('An error occurred during authentication.')}",
                status_code=303,
            )
    else:
        # Offline / Demo mode
        if getattr(settings, "demo_mode", True):
            from app.core.demo_accounts import authenticate_demo_staff
            user = authenticate_demo_staff(staff_id_or_email, password)
            if not user or user.get("role_name") not in ("Staff", "Admin"):
                return RedirectResponse(
                    f"/staff/login?error={quote('Invalid Staff ID or password.')}",
                    status_code=303,
                )
            response = RedirectResponse("/staff/dashboard", status_code=303)
            _set_session(response, user)
            return response
        else:
            return RedirectResponse(
                f"/staff/login?error={quote('Database not yet connected and demo mode is disabled.')}",
                status_code=303,
            )


@router.get("/change-password", response_class=HTMLResponse)
async def staff_change_password_page(request: Request):
    user = _require_staff(request, allow_password_reset=True)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)
    return templates.TemplateResponse(
        "staff/change_password.html",
        {
            "request": request,
            "user": user,
            "db_enabled": settings.db_enabled,
            "error": request.query_params.get("error"),
        },
    )


@router.post("/change-password")
async def staff_change_password_submit(
    request: Request,
    password: str = Form(...),
    confirm_password: str = Form(...),
    current_password: str = Form(None),
):
    user = _require_staff(request, allow_password_reset=True)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)
    if password != confirm_password:
        return RedirectResponse(
            f"/staff/change-password?error={quote('Passwords do not match.')}",
            status_code=303,
        )
    if not settings.db_enabled:
        return RedirectResponse(
            f"/staff/change-password?error={quote('Password changes require the connected database.')}",
            status_code=303,
        )

    try:
        from app.repositories import auth_repository as ar
        ar.change_staff_password(
            user["staff_id"],
            password,
            current_password=current_password,
        )
        user["password_reset_required"] = False
        response = RedirectResponse("/staff/dashboard", status_code=303)
        _set_session(response, user)
        return response
    except ValueError as exc:
        return RedirectResponse(
            f"/staff/change-password?error={quote(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        logger.exception("Staff password change failed: %s", exc)
        return RedirectResponse(
            f"/staff/change-password?error={quote('Password could not be changed. Please try again.')}",
            status_code=303,
        )



# ── Logout ─────────────────────────────────────────────────────────────────────

@router.post("/logout")
async def staff_logout(request: Request):
    response = RedirectResponse("/staff/login", status_code=303)
    response.delete_cookie(
        key=settings.session_cookie_name,
        secure=settings.environment.lower() not in {"development", "test"},
    )
    return response

# ── Dashboard ──────────────────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def staff_dashboard(
    request: Request,
    search: str = "",
    status_filter: str = "All",
):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)

    dashboard_data = None
    complaints = []
    db_error = None

    if settings.db_enabled:
        try:
            from app.repositories import admin_repository as ar
            from app.repositories import complaint_repository as cr
            dashboard_data = ar.get_staff_dashboard(user["staff_id"])
            complaints = cr.get_assigned_complaints(
                user["staff_id"],
                dept_id=user["dept_id"],
                search=search or None,
                status=status_filter if status_filter != "All" else None,
            )
        except Exception as exc:
            logger.error("Staff dashboard error: %s", exc)
            db_error = "Database unavailable. Please try again later."

    return templates.TemplateResponse(
        "staff/dashboard.html",
        {
            "request": request,
            "user": user,
            "dashboard": dashboard_data,
            "complaints": complaints,
            "filters": {"search": search, "status": status_filter},
            "db_enabled": settings.db_enabled,
            "db_error": db_error,
        },
    )


# ── Complaint List ─────────────────────────────────────────────────────────────

@router.get("/complaints", response_class=HTMLResponse)
async def staff_complaints(
    request: Request,
    search: str = "",
    status_filter: str = "All",
    priority: str = "All",
):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)

    complaints = []
    db_error = None

    if settings.db_enabled:
        try:
            from app.repositories import complaint_repository as cr
            complaints = cr.get_assigned_complaints(
                user["staff_id"],
                dept_id=user["dept_id"],
                search=search or None,
                status=status_filter if status_filter != "All" else None,
                priority=priority if priority != "All" else None,
            )
        except Exception as exc:
            logger.error("Staff complaints list error: %s", exc)
            db_error = "Database unavailable. Please try again later."

    return templates.TemplateResponse(
        "staff/complaint_list.html",
        {
            "request": request,
            "user": user,
            "complaints": complaints,
            "filters": {"search": search, "status": status_filter, "priority": priority},
            "db_enabled": settings.db_enabled,
            "db_error": db_error,
        },
    )


# ── Complaint Detail ───────────────────────────────────────────────────────────

@router.get("/complaints/{complaint_id}", response_class=HTMLResponse)
async def staff_complaint_detail(request: Request, complaint_id: int):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)

    if not settings.db_enabled:
        return templates.TemplateResponse(
            "staff/complaint_detail.html",
            {
                "request": request,
                "user": user,
                "complaint": None,
                "history": [],
                "attachments": [],
                "db_enabled": False,
                "error": "Database not yet connected.",
            },
        )

    try:
        from app.repositories import complaint_repository as cr
        data = cr.get_complaint_details(complaint_id, user)
    except PermissionError as exc:
        return RedirectResponse(
            f"/staff/dashboard?error={quote('The complaint could not be loaded.')}", status_code=303
        )
    except ValueError as exc:
        return RedirectResponse(
            f"/staff/dashboard?error={quote('The complaint could not be loaded.')}", status_code=303
        )
    except Exception as exc:
        logger.error("Staff complaint detail error: %s", exc)
        return RedirectResponse(
            f"/staff/dashboard?error={quote('Failed to load complaint detail.')}",
            status_code=303,
        )

    return templates.TemplateResponse(
        "staff/complaint_detail.html",
        {
            "request": request,
            "user": user,
            "complaint": data["complaint"],
            "history": data["history"],
            "attachments": data["attachments"],
            "csrf_cookie_name": settings.csrf_cookie_name,
            "db_enabled": settings.db_enabled,
            "error": request.query_params.get("error"),
            "success": request.query_params.get("success"),
        },
    )


# ── Status Update ──────────────────────────────────────────────────────────────

@router.post("/complaints/{complaint_id}/status")
async def update_status(
    request: Request,
    complaint_id: int,
    new_status: str = Form(...),
    remarks: str = Form(...),
):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)

    if not settings.db_enabled:
        return RedirectResponse(
            f"/staff/complaints/{complaint_id}?error={quote('Database not connected.')}",
            status_code=303,
        )

    try:
        from app.repositories import complaint_repository as cr
        # The shared SQL login cannot distinguish application roles; FastAPI does.
        staff_id = user["staff_id"] if user.get("role_name") == "Staff" else None
        cr.update_complaint_status(
            staff_id=staff_id,
            complaint_id=complaint_id,
            new_status=new_status,
            remarks=remarks,
            actor_name=user.get("full_name"),
        )
        return RedirectResponse(
            f"/staff/complaints/{complaint_id}?success={quote(f'Status updated to {new_status}.')}",
            status_code=303,
        )
    except (ValueError, PermissionError) as exc:
        return RedirectResponse(
            f"/staff/complaints/{complaint_id}?error={quote('The complaint could not be updated.')}",
            status_code=303,
        )
    except Exception as exc:
        logger.exception("Status update error: %s", exc)
        return RedirectResponse(
            f"/staff/complaints/{complaint_id}?error={quote('Failed to update status.')}",
            status_code=303,
        )


# ── Profile ────────────────────────────────────────────────────────────────────

@router.get("/profile", response_class=HTMLResponse)
async def staff_profile(request: Request):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)

    profile = user
    db_error = None
    if settings.db_enabled:
        try:
            from app.repositories import auth_repository as ar
            profile = ar.get_staff_profile(user["staff_id"])
            if not profile:
                raise ValueError("The staff profile could not be found.")
        except Exception as exc:
            logger.exception("Could not load Staff profile.")
            profile = user
            db_error = "Your profile could not be loaded. Please try again later."

    return templates.TemplateResponse(
        "staff/profile.html",
        {
            "request": request,
            "user": user,
            "profile": profile,
            "db_enabled": settings.db_enabled,
            "db_error": db_error,
            "error": request.query_params.get("error"),
            "success": request.query_params.get("success"),
        },
    )


@router.post("/profile")
async def staff_profile_update(
    request: Request,
    full_name: str = Form(...),
    phone: str = Form(""),
    designation: str = Form(...),
):
    user = _require_staff(request)
    if not user:
        return RedirectResponse("/staff/login", status_code=303)
    if not settings.db_enabled:
        return RedirectResponse(
            f"/staff/profile?error={quote('Profile updates require the connected database.')}",
            status_code=303,
        )

    try:
        from app.repositories import auth_repository as ar
        updated = ar.update_staff_profile(
            user["staff_id"],
            full_name=full_name,
            phone=phone,
            designation=designation,
        )
        user.update(updated)
        response = RedirectResponse(
            f"/staff/profile?success={quote('Profile updated.')}",
            status_code=303,
        )
        _set_session(response, user)
        return response
    except ValueError as exc:
        return RedirectResponse(
            f"/staff/profile?error={quote(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        logger.exception("Staff profile update failed.")
        return RedirectResponse(
            f"/staff/profile?error={quote('Your profile could not be updated. Please try again.')}",
            status_code=303,
        )
