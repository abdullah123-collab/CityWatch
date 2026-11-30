"""
Tests for form submissions, field validation rules, and honest offline reporting.
"""
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.core.security import create_session_cookie

client = TestClient(app, follow_redirects=False)


# ── Registration Validation ───────────────────────────────────────────────────

def test_registration_rejects_password_mismatch():
    form_data = {
        "full_name": "Test Citizen",
        "email": "test@example.com",
        "phone": "+1 (555) 012-3456",
        "address": "123 Main St",
        "password": "Password123!",
        "confirm_password": "DifferentPassword123!",
    }
    response = client.post("/register", data=form_data)
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Passwords do not match" in decoded_loc


def test_registration_rejects_short_password():
    form_data = {
        "full_name": "Test Citizen",
        "email": "test@example.com",
        "phone": "+1 (555) 012-3456",
        "address": "123 Main St",
        "password": "short",
        "confirm_password": "short",
    }
    response = client.post("/register", data=form_data)
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "at least 8 characters" in decoded_loc


def test_registration_rejects_invalid_phone():
    form_data = {
        "full_name": "Test Citizen",
        "email": "test@example.com",
        "phone": "abc-invalid",
        "address": "123 Main St",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    response = client.post("/register", data=form_data)
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "valid phone number" in decoded_loc


def test_registration_honestly_reports_offline_db(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    form_data = {
        "full_name": "Valid Citizen",
        "email": "valid@example.com",
        "phone": "+1 (555) 012-3456",
        "address": "123 Main St",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    response = client.post("/register", data=form_data)
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Database not yet connected" in decoded_loc


# ── Login Honest Reporting ────────────────────────────────────────────────────

def test_citizen_login_honestly_reports_offline_db(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    monkeypatch.setattr(settings, "demo_mode", False)
    response = client.post("/login", data={"email": "c@example.com", "password": "pass"})
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Database not yet connected" in decoded_loc



def test_staff_login_honestly_reports_offline_db(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    monkeypatch.setattr(settings, "demo_mode", False)
    response = client.post("/staff/login", data={"dept_id": "1", "email": "s@citywatch.gov", "password": "pass"})
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Database not yet connected" in decoded_loc


def test_admin_login_honestly_reports_offline_db(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    monkeypatch.setattr(settings, "demo_mode", False)
    response = client.post("/admin/login", data={"email": "admin@citywatch.gov", "password": "pass"})
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Database not yet connected" in decoded_loc



# ── Complaint Submission Validation ───────────────────────────────────────────

def test_complaint_submit_honestly_reports_offline_db(monkeypatch):
    monkeypatch.setattr(settings, "db_enabled", False)
    user = {
        "account_id": 1,
        "role_name": "Citizen",
        "citizen_id": 101,
        "full_name": "Sarah Connor",
    }
    client.cookies.set(settings.session_cookie_name, create_session_cookie(user))
    client.get("/")
    csrf_token = client.cookies.get(settings.csrf_cookie_name)

    payload = {
        "dept_id": "1",
        "title": "Broken Streetlight",
        "category": "Electrical",
        "priority": "Medium",
        "description": "Streetlight at corner has been off for a week.",
        "area_name": "Sector 4",
        "city": "Metropolis",
        "district": "North",
        "pincode": "44000",
    }
    response = client.post("/complaints/new", data={**payload, "csrf_token": csrf_token})
    assert response.status_code == 303
    decoded_loc = unquote(response.headers["location"])
    assert "Database not yet connected" in decoded_loc


# ── Detailed Registration & Form Preservation Verification ────────────────────

def test_registration_password_mismatch_preserves_form_data_and_clears_passwords():
    redirect_client = TestClient(app, follow_redirects=True)
    form_data = {
        "full_name": "Farhan Tariq",
        "email": "farhan.tariq@example.com",
        "phone": "03009876543",
        "address": "House 12, Street 4, Islamabad",
        "password": "Password123!",
        "confirm_password": "MismatchPassword456!",
    }
    response = redirect_client.post("/register", data=form_data)
    assert response.status_code == 200
    assert "Passwords do not match." in response.text
    # Verify non-sensitive fields are preserved
    assert 'value="Farhan Tariq"' in response.text
    assert 'value="farhan.tariq@example.com"' in response.text
    assert 'value="03009876543"' in response.text
    assert 'value="House 12, Street 4, Islamabad"' in response.text
    # Verify passwords are NOT preserved in the form
    assert 'value="Password123!"' not in response.text
    assert 'value="MismatchPassword456!"' not in response.text


def test_registration_rejects_missing_required_fields():
    redirect_client = TestClient(app, follow_redirects=True)
    # 1. Missing full name
    res = redirect_client.post("/register", data={
        "full_name": "",
        "email": "test@example.com",
        "phone": "03001234567",
        "address": "123 Main St",
        "password": "Password123!",
        "confirm_password": "Password123!",
    })
    assert "Full name is required." in res.text
    assert 'value="test@example.com"' in res.text

    # 2. Invalid email format
    res = redirect_client.post("/register", data={
        "full_name": "Test Citizen",
        "email": "not-an-email",
        "phone": "03001234567",
        "address": "123 Main St",
        "password": "Password123!",
        "confirm_password": "Password123!",
    })
    assert "Please enter a valid email address." in res.text
    assert 'value="Test Citizen"' in res.text


def test_registration_duplicate_email_pre_check(monkeypatch):
    from app.repositories import auth_repository as ar
    monkeypatch.setattr(settings, "db_enabled", True)
    monkeypatch.setattr(ar, "is_email_registered", lambda e: True)

    redirect_client = TestClient(app, follow_redirects=True)
    form_data = {
        "full_name": "Existing User",
        "email": "existing@example.com",
        "phone": "03001234567",
        "address": "Existing Address",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    response = redirect_client.post("/register", data=form_data)
    assert response.status_code == 200
    assert "This email is already registered. Please use another email or log in." in response.text
    assert 'value="Existing User"' in response.text
    assert 'value="existing@example.com"' in response.text
    assert 'value="03001234567"' in response.text


def test_registration_handles_concurrent_unique_constraint_collision(monkeypatch):
    import pyodbc
    from app.repositories import auth_repository as ar
    monkeypatch.setattr(settings, "db_enabled", True)
    # Pre-check passes (simulating concurrent race condition)
    monkeypatch.setattr(ar, "is_email_registered", lambda e: False)

    def mock_register_citizen(*args, **kwargs):
        raise pyodbc.IntegrityError(
            "23000",
            "[23000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]Violation of UNIQUE KEY constraint (2627)."
        )

    monkeypatch.setattr(ar, "register_citizen", mock_register_citizen)

    redirect_client = TestClient(app, follow_redirects=True)
    form_data = {
        "full_name": "Race User",
        "email": "race@example.com",
        "phone": "03001234567",
        "address": "Race Address",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    response = redirect_client.post("/register", data=form_data)
    assert response.status_code == 200
    assert "This email is already registered. Please use another email or log in." in response.text
    assert 'value="Race User"' in response.text


def test_registration_database_unavailable_graceful_handling(monkeypatch):
    import pyodbc
    from app.repositories import auth_repository as ar
    monkeypatch.setattr(settings, "db_enabled", True)

    def mock_is_email_error(e):
        raise pyodbc.OperationalError("08001", "Connection failed")

    monkeypatch.setattr(ar, "is_email_registered", mock_is_email_error)

    redirect_client = TestClient(app, follow_redirects=True)
    form_data = {
        "full_name": "Offline User",
        "email": "offline@example.com",
        "phone": "03001234567",
        "address": "Offline Address",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    response = redirect_client.post("/register", data=form_data)
    assert response.status_code == 200
    assert "Database unavailable. Please try again later." in response.text
    assert 'value="Offline User"' in response.text
    assert 'value="offline@example.com"' in response.text


def test_registration_and_login_full_cycle(monkeypatch):
    """
    Test registration and login against live database if enabled,
    or mocked repository if offline.
    """
    import time
    from app.repositories import auth_repository as ar

    monkeypatch.setattr(settings, "db_enabled", True)
    monkeypatch.setattr(settings, "db_application_identity_verified", True)
    monkeypatch.setattr(settings, "db_trust_server_certificate", True)

    unique_email = f"citizen_cycle_{int(time.time() * 1000)}@citywatch.test"
    form_data = {
        "full_name": "Cycle Citizen",
        "email": unique_email,
        "phone": "03001122334",
        "address": "Street 9, Blue Area",
        "password": "StrongPassword123!",
        "confirm_password": "StrongPassword123!",
    }

    reg_client = TestClient(app, follow_redirects=False)
    reg_res = reg_client.post("/register", data=form_data)
    assert reg_res.status_code == 303
    assert reg_res.headers["location"] == "/dashboard"
    session_cookie = reg_res.cookies.get(settings.session_cookie_name)
    assert session_cookie is not None

    # Now verify the newly registered citizen can log in via /login
    login_client = TestClient(app, follow_redirects=False)
    login_res = login_client.post("/login", data={
        "email": unique_email,
        "password": "StrongPassword123!",
    })
    assert login_res.status_code == 303
    assert login_res.headers["location"] == "/dashboard"
    assert login_res.cookies.get(settings.session_cookie_name) is not None

    # Verify duplicate registration is now blocked
    dup_res = reg_client.post("/register", data=form_data)
    assert dup_res.status_code == 303
    decoded_loc = unquote(dup_res.headers["location"])
    assert "This email is already registered. Please use another email or log in." in decoded_loc

