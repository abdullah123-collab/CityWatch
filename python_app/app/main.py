"""
CityWatch Python Web Application — Main Entry Point

FastAPI application serving Jinja2 server-rendered HTML and REST endpoints for:
  /          → Citizen Portal (landing, login, register, dashboard, complaints)
  /staff/    → Staff Portal
  /admin/    → Admin Portal
"""
from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.core.security import csrf_token_is_valid
from app.core.templates import templates

# ── Routers ────────────────────────────────────────────────────────────────────
from app.routers import citizen, staff, admin, complaint_details

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Application ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="CityWatch",
    description="Municipal Civic Grievance Management System — Python/Jinja2 frontend",
    version="2.0.0",
    docs_url="/api-docs" if settings.debug else None,
    redoc_url=None,
)

# ── Static files ───────────────────────────────────────────────────────────────
_static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

# ── Include Routers ────────────────────────────────────────────────────────────
app.include_router(citizen.router)
app.include_router(staff.router, prefix="/staff")
app.include_router(admin.router, prefix="/admin")
app.include_router(complaint_details.router)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    csrf_token = request.cookies.get(settings.csrf_cookie_name)
    if not csrf_token:
        csrf_token = secrets.token_urlsafe(32)
    request.state.csrf_token = csrf_token

    csrf_exempt_paths = {"/login", "/register", "/staff/login", "/admin/login"}
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and settings.session_cookie_name in request.cookies
        and request.url.path not in csrf_exempt_paths
    ):
        submitted_token = request.headers.get("x-csrf-token")
        if not submitted_token:
            await request.body()
            form = await request.form()
            submitted_token = form.get("csrf_token")
        if not csrf_token_is_valid(request, submitted_token):
            return PlainTextResponse("CSRF validation failed.", status_code=403)

    response = await call_next(request)
    if settings.csrf_cookie_name not in request.cookies:
        response.set_cookie(
            key=settings.csrf_cookie_name,
            value=csrf_token,
            max_age=settings.session_max_age_seconds,
            httponly=False,
            secure=settings.environment.lower() not in {"development", "test"},
            samesite="lax",
        )
    return response


# ── Health endpoints ───────────────────────────────────────────────────────────
@app.get("/health", tags=["system"])
@app.get("/api/health", tags=["system"])
def health():
    from datetime import datetime, timezone
    return {
        "status": "ok",
        "service": "CityWatch Python Web Application",
        "time": datetime.now(timezone.utc).isoformat(),
        "database": "enabled" if settings.db_enabled else "disabled_pending_approval",
        "environment": settings.environment,
    }


# ── Convenience API endpoints ──────────────────────────────────────────────────
@app.get("/api/departments", tags=["system"])
def api_departments():
    from app.routers.citizen import _get_departments
    return {"departments": _get_departments()}



# ── Global error handlers ──────────────────────────────────────────────────────
@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse(
            {"detail": getattr(exc, "detail", "Not found.")},
            status_code=404,
        )
    return templates.TemplateResponse(
        "shared/error.html",
        {"request": request, "code": 404, "message": "Page not found."},
        status_code=404,
    )


@app.exception_handler(500)
async def server_error(request: Request, exc):
    logger.exception("Unhandled server error: %s", exc)
    return templates.TemplateResponse(
        "shared/error.html",
        {"request": request, "code": 500, "message": "An internal error occurred."},
        status_code=500,
    )
