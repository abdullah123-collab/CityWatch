import asyncio
import re
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app
from app.repositories import admin_repository
from app.repositories import complaint_repository as complaints
from app.routers import admin
from app.routers import staff


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_admin_portal_rejects_non_admin_session(monkeypatch):
    monkeypatch.setattr(security.settings, "db_enabled", False)
    client = TestClient(app)
    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie({"role_name": "Citizen", "citizen_id": 7}),
    )

    response = client.get("/admin/", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


def test_staff_portal_rejects_citizen_session(monkeypatch):
    monkeypatch.setattr(security.settings, "db_enabled", False)
    client = TestClient(app)
    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie({"role_name": "Citizen", "citizen_id": 7}),
    )

    response = client.get("/staff/dashboard", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/staff/login"


def test_offline_portal_smoke_and_authorized_role_pages(monkeypatch):
    monkeypatch.setattr(security.settings, "db_enabled", False)
    monkeypatch.setattr(security.settings, "demo_mode", True)

    client = TestClient(app)
    for path in ("/", "/health", "/staff/login", "/admin/login"):
        assert client.get(path).status_code == 200

    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie(
            {"role_name": "Staff", "staff_id": 4, "full_name": "Test Officer"}
        ),
    )
    assert client.get("/staff/profile").status_code == 200

    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie(
            {"role_name": "Admin", "staff_id": 1, "full_name": "Test Admin"}
        ),
    )
    assert client.get("/admin/dashboard").status_code == 200


def test_complaint_details_hide_phone_from_citizens(monkeypatch):
    row = {
        "complaint_id": 12,
        "citizen_id": 7,
        "staff_id": 4,
        "citizen_phone": "03001234567",
    }
    monkeypatch.setattr(complaints.db, "fetchone", lambda *args: row)
    monkeypatch.setattr(complaints.db, "fetchall", lambda *args: [])

    result = complaints.get_complaint_details(
        12, {"role_name": "Citizen", "citizen_id": 7}
    )

    assert "citizen_phone" not in result["complaint"]


def test_complaint_details_enforce_citizen_ownership(monkeypatch):
    row = {"complaint_id": 12, "citizen_id": 7, "staff_id": 4}
    monkeypatch.setattr(complaints.db, "fetchone", lambda *args: row)

    try:
        complaints.get_complaint_details(
            12, {"role_name": "Citizen", "citizen_id": 8}
        )
    except PermissionError:
        pass
    else:
        raise AssertionError("A different citizen must not access the complaint.")


def test_status_update_uses_five_parameter_procedure_contract(monkeypatch):
    class Cursor:
        executed = None

        def execute(self, query, parameters):
            self.executed = (query, parameters)

        def fetchone(self):
            return (12, "Pending", "In Progress", False)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(complaints.db, "transaction", transaction)

    result = complaints.update_complaint_status(
        4, 12, "In Progress", "Inspection started", "Officer"
    )

    assert cursor.executed[0] == "EXEC dbo.sp_UpdateComplaintStatus ?, ?, ?, ?, ?"
    assert cursor.executed[1] == (
        12,
        4,
        "In Progress",
        "Inspection started",
        "Officer",
    )
    assert len(cursor.executed[1]) == 5
    assert result["new_status"] == "In Progress"


def test_feedback_comment_limit_is_checked_before_database_access(monkeypatch):
    def unexpected_transaction():
        raise AssertionError("Database access must not occur for invalid feedback.")

    monkeypatch.setattr(complaints.db, "transaction", unexpected_transaction)

    try:
        complaints.add_feedback(12, 7, 5, "x" * 1001)
    except ValueError as exc:
        assert "1000 characters" in str(exc)
    else:
        raise AssertionError("Oversized feedback must be rejected.")


def test_admin_rejects_unknown_staff_status_without_repository_call(monkeypatch):
    monkeypatch.setattr(admin, "_require_admin", lambda request: {"role_name": "Admin"})
    monkeypatch.setattr(admin.settings, "db_enabled", True)

    response = asyncio.run(admin.admin_toggle_staff_status(None, 4, "enabled"))

    assert response.status_code == 303
    assert "Invalid%20staff%20account%20status" in response.headers["location"]


def test_admin_complaint_detail_loads_department_eligible_staff(monkeypatch):
    complaint = {"complaint_id": 42, "dept_id": 8, "status": "Pending"}
    eligible_staff = [{"staff_id": 12, "full_name": "Test Officer"}]
    calls = []

    monkeypatch.setattr(admin, "_require_admin", lambda request: {"role_name": "Admin"})
    monkeypatch.setattr(admin.settings, "db_enabled", True)
    monkeypatch.setattr(
        complaints,
        "get_complaint_details",
        lambda complaint_id, user: {
            "complaint": complaint,
            "history": [],
            "attachments": [],
            "feedback": [],
        },
    )

    def get_assignable_staff(dept_id, complaint_id):
        calls.append((dept_id, complaint_id))
        return eligible_staff

    monkeypatch.setattr(admin_repository, "get_assignable_staff", get_assignable_staff)
    monkeypatch.setattr(
        admin.templates,
        "TemplateResponse",
        lambda template_name, context: context,
    )

    context = asyncio.run(admin.admin_complaint_detail(SimpleNamespace(query_params={}), 42))

    assert calls == [(8, 42)]
    assert context["available_staff"] == eligible_staff
    assert context["can_assign"] is True


def test_admin_complaint_detail_disables_assignment_for_closed_complaints(monkeypatch):
    complaint = {"complaint_id": 42, "dept_id": 8, "status": "Resolved"}

    monkeypatch.setattr(admin, "_require_admin", lambda request: {"role_name": "Admin"})
    monkeypatch.setattr(admin.settings, "db_enabled", True)
    monkeypatch.setattr(
        complaints,
        "get_complaint_details",
        lambda complaint_id, user: {
            "complaint": complaint,
            "history": [],
            "attachments": [],
            "feedback": [],
        },
    )
    monkeypatch.setattr(
        admin_repository,
        "get_assignable_staff",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("Closed complaints must not load assignment candidates.")
        ),
    )
    monkeypatch.setattr(
        admin.templates,
        "TemplateResponse",
        lambda template_name, context: context,
    )

    context = asyncio.run(admin.admin_complaint_detail(SimpleNamespace(query_params={}), 42))

    assert context["available_staff"] == []
    assert context["can_assign"] is False


def test_complaint_category_is_derived_from_active_department(monkeypatch):
    class Cursor:
        def __init__(self):
            self.results = [("Water Issues",), (10,), (21,)]
            self.executed = []

        def execute(self, query, parameters=()):
            self.executed.append((query, parameters))

        def fetchone(self):
            return self.results.pop(0)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(complaints.db, "transaction", transaction)
    monkeypatch.setattr(complaints.db, "fetchone", lambda *args: None)
    monkeypatch.setattr(complaints, "_write_audit", lambda *args: None)

    result = complaints.create_complaint(
        citizen_id=7,
        dept_id=3,
        title="Leaking pipe",
        description="Water is leaking onto the road.",
        category="Client supplied category",
        priority="Medium",
        location={"areaName": "Main Street", "city": "Lahore", "district": "Central"},
    )

    complaint_insert = next(
        parameters
        for query, parameters in cursor.executed
        if "INSERT INTO dbo.Complaint" in query
    )
    assert result == {"complaint_id": 21}
    assert complaint_insert[5] == "Water Issues"


def test_staff_provisioning_generates_password_and_enforces_department_cap(monkeypatch):
    class Cursor:
        def __init__(self, active_count):
            self.results = [(3,), (active_count,), (17,)]
            self.executed = []

        def execute(self, query, parameters=()):
            self.executed.append((query, parameters))

        def fetchone(self):
            return self.results.pop(0)

    created_cursor = Cursor(active_count=1)

    @contextmanager
    def create_transaction():
        yield created_cursor

    monkeypatch.setattr(admin_repository.db, "transaction", create_transaction)
    monkeypatch.setattr(admin_repository, "hash_password", lambda password: f"hash:{password}")
    monkeypatch.setattr(admin_repository, "_write_audit", lambda *args: None)

    created = admin_repository.create_staff_account(
        full_name="Test Officer",
        email="officer@example.com",
        phone="03001234567",
        designation="Field Officer",
        dept_id=3,
    )

    account_insert = next(
        (query, parameters)
        for query, parameters in created_cursor.executed
        if "INSERT INTO dbo.Auth_Account" in query
    )
    assert created["temporary_password"]
    assert account_insert[1][1] == f"hash:{created['temporary_password']}"
    assert "password_reset_required" in account_insert[0]
    assert "VALUES ('Staff', ?, ?, 'Staff', 1, 1)" in account_insert[0]

    capped_cursor = Cursor(active_count=2)

    @contextmanager
    def capped_transaction():
        yield capped_cursor

    monkeypatch.setattr(admin_repository.db, "transaction", capped_transaction)

    try:
        admin_repository.create_staff_account(
            full_name="Another Officer",
            email="another@example.com",
            phone="03001234568",
            designation="Field Officer",
            dept_id=3,
        )
    except ValueError as exc:
        assert "two active staff accounts" in str(exc)
    else:
        raise AssertionError("A third active staff account must be rejected.")

    assert not any("INSERT INTO dbo.Staff" in query for query, _ in capped_cursor.executed)


def test_staff_id_login_sends_first_login_users_to_password_change(monkeypatch):
    from app.repositories import auth_repository

    calls = []

    def login_staff(identifier, password):
        calls.append((identifier, password))
        return {
            "staff_id": 7,
            "role_name": "Staff",
            "password_reset_required": True,
        }

    monkeypatch.setattr(staff.settings, "db_enabled", True)
    monkeypatch.setattr(auth_repository, "login_staff", login_staff)

    response = asyncio.run(
        staff.staff_login_submit(
            SimpleNamespace(),
            identifier="7",
            password="temporary-password",
        )
    )

    assert calls == [("7", "temporary-password")]
    assert response.status_code == 303
    assert response.headers["location"] == "/staff/change-password"


def test_staff_session_is_forced_to_change_password_after_admin_reset(monkeypatch):
    from app.repositories import auth_repository

    user = {
        "account_id": 8,
        "staff_id": 3,
        "role_name": "Staff",
        "account_source": "sql_server",
    }
    monkeypatch.setattr(staff.settings, "db_enabled", True)
    monkeypatch.setattr(staff, "get_current_user", lambda request: user)
    monkeypatch.setattr(
        auth_repository,
        "get_staff_account_state",
        lambda account_id, staff_id: {
            "is_active": True,
            "password_reset_required": True,
            "role_name": "Staff",
            "dept_id": 3,
            "dept_name": "Sanitation",
        },
    )

    try:
        staff._require_staff(
            SimpleNamespace(url=SimpleNamespace(path="/staff/dashboard"))
        )
    except Exception as exc:
        assert exc.status_code == 303
        assert exc.headers["Location"] == "/staff/change-password"
    else:
        raise AssertionError("A reset Staff account must be redirected to change password.")


def test_deactivated_admin_session_is_rejected(monkeypatch):
    from app.repositories import auth_repository

    user = {
        "account_id": 26,
        "staff_id": 6,
        "role_name": "Admin",
        "account_source": "sql_server",
    }
    monkeypatch.setattr(admin.settings, "db_enabled", True)
    monkeypatch.setattr(admin, "get_current_user", lambda request: user)
    monkeypatch.setattr(
        auth_repository,
        "get_staff_account_state",
        lambda account_id, staff_id: {
            "is_active": False,
            "password_reset_required": False,
            "role_name": "Admin",
        },
    )

    assert admin._require_admin(SimpleNamespace()) is None


def test_staff_cannot_keep_the_temporary_password(monkeypatch):
    from app.repositories import auth_repository

    class Cursor:
        def __init__(self):
            self.executed = []

        def execute(self, query, parameters=()):
            self.executed.append((query, parameters))

        def fetchone(self):
            return (8, "temporary-hash", True)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(auth_repository.db, "transaction", transaction)
    monkeypatch.setattr(
        auth_repository,
        "verify_password",
        lambda password, hashed: password == "Temp123!" and hashed == "temporary-hash",
    )

    try:
        auth_repository.change_staff_password(3, "Temp123!")
    except ValueError as exc:
        assert "different from your current password" in str(exc)
    else:
        raise AssertionError("Staff must replace the generated temporary password.")

    assert len(cursor.executed) == 1


def test_staff_password_change_and_admin_staff_templates_render(monkeypatch):
    monkeypatch.setattr(security.settings, "db_enabled", False)
    monkeypatch.setattr(security.settings, "demo_mode", True)
    client = TestClient(app)
    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie(
            {
                "role_name": "Staff",
                "staff_id": 3,
                "password_reset_required": True,
            }
        ),
    )

    password_response = client.get("/staff/change-password")

    assert password_response.status_code == 200
    assert "Change Your Password" in password_response.text

    client.cookies.set(
        security.settings.session_cookie_name,
        security.create_session_cookie(
            {"role_name": "Admin", "staff_id": 100, "full_name": "Test Admin"}
        ),
    )
    staff_response = client.get("/admin/staff")

    assert staff_response.status_code == 200
    assert "Create Staff Account" in staff_response.text


def test_offline_demo_staff_passwords_are_distinct():
    from app.core.demo_accounts import authenticate_demo_staff

    demo_passwords = (
        "DemoStaffOne123!",
        "DemoStaffTwo456!",
        "DemoStaffThree789!",
        "DemoStaffFour012!",
    )
    for staff_id, password in enumerate(demo_passwords, start=1):
        assert authenticate_demo_staff(str(staff_id), password)
    assert authenticate_demo_staff("1", demo_passwords[1]) is None


def test_sql_actor_limits_and_status_signature_match_repository():
    sql = (PROJECT_ROOT / "Database" / "02_Database_Features.sql").read_text(
        encoding="utf-8"
    )
    status_start = sql.index("CREATE OR ALTER PROCEDURE dbo.sp_UpdateComplaintStatus")
    status_end = sql.index("\nGO", status_start)
    status_procedure = sql[status_start:status_end]
    status_parameters = status_procedure.split("WITH EXECUTE AS OWNER", 1)[0]
    assign_start = sql.index("CREATE OR ALTER PROCEDURE dbo.sp_AssignComplaint")
    assign_end = sql.index("\nGO", assign_start)
    assign_procedure = sql[assign_start:assign_end]

    assert re.findall(r"^\s*(@\w+)\s+", status_parameters, re.MULTILINE) == [
        "@ComplaintId",
        "@StaffId",
        "@NewStatus",
        "@Remarks",
        "@ActorName",
    ]
    assert "@ActorName NVARCHAR(100)" in status_procedure
    assert "Actor name must be 50 characters or fewer." in status_procedure
    assert "Administrator name must be 50 characters or fewer." in assign_procedure
    assert "CREATE OR ALTER TRIGGER dbo.TR_Complaint_StatusAudit" in sql
    assert "Audit actor name must be 50 characters or fewer." in sql


def test_staff_signup_form_has_only_three_inputs_and_database_departments(monkeypatch):
    from app.repositories import admin_repository

    departments = [
        {"dept_id": 1, "dept_name": "Electricity", "category": "Electricity"},
        {"dept_id": 2, "dept_name": "Roads & Infrastructure", "category": "Roads & Infrastructure"},
        {"dept_id": 3, "dept_name": "Sanitation", "category": "Sanitation"},
        {"dept_id": 4, "dept_name": "Waste Management", "category": "Waste Management"},
        {"dept_id": 8, "dept_name": "Water Issues", "category": "Water Issues"},
    ]
    monkeypatch.setattr(staff.settings, "db_enabled", True)
    monkeypatch.setattr(admin_repository, "get_all_departments", lambda: departments)

    response = TestClient(app).get("/staff/signup")

    assert response.status_code == 200
    assert re.findall(
        r'<(?:input|select)\b[^>]*\bname="([^"]+)"',
        response.text,
    ) == [
        "dept_id",
        "email",
        "password",
    ]
    page = response.text.replace("&amp;", "&")
    assert re.findall(r'<option value="[^"]*">([^<]+)</option>', page) == [
        "Select your department",
        *(department["dept_name"] for department in departments),
    ]
    for department in departments:
        assert department["dept_name"] in page
    assert "name=\"full_name\"" not in page
    assert "name=\"phone\"" not in page
    assert "name=\"designation\"" not in page


def test_citizen_landing_surfaces_department_database_errors(monkeypatch):
    from app.repositories import admin_repository

    def fail_department_query():
        raise RuntimeError("SQL department schema mismatch")

    monkeypatch.setattr(staff.settings, "db_enabled", True)
    monkeypatch.setattr(admin_repository, "get_all_departments", fail_department_query)

    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert "Departments could not be loaded. Please try again later." in response.text
    assert "available once the database is connected" not in response.text


def test_staff_signup_creates_only_safe_session_fields(monkeypatch):
    from app.repositories import auth_repository

    calls = []

    def register_staff(**fields):
        calls.append(fields)
        return {
            "account_id": 9,
            "staff_id": 42,
            "email": "new.staff@example.com",
            "dept_id": 8,
            "dept_name": "Water Issues",
            "role_name": "Staff",
            "account_source": "sql_server",
        }

    monkeypatch.setattr(staff.settings, "db_enabled", True)
    monkeypatch.setattr(auth_repository, "register_staff", register_staff)

    response = asyncio.run(
        staff.staff_signup_submit(
            SimpleNamespace(),
            dept_id=8,
            email="new.staff@example.com",
            password="SecurePass123!",
        )
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/staff/login?success=")
    assert calls == [
        {
            "email": "new.staff@example.com",
            "password": "SecurePass123!",
            "dept_id": 8,
        }
    ]
    assert "SecurePass123!" not in response.headers["location"]


def test_staff_registration_hashes_password_and_persists_selected_department(monkeypatch):
    from app.repositories import auth_repository

    class Cursor:
        def __init__(self):
            self.results = [(8,), None, (1,), (42,), (91,), ("Water Issues",)]
            self.executed = []

        def execute(self, query, parameters=()):
            self.executed.append((query, parameters))

        def fetchone(self):
            return self.results.pop(0)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(auth_repository.db, "transaction", transaction)
    monkeypatch.setattr(auth_repository, "hash_password", lambda password: "bcrypt-hash")
    monkeypatch.setattr(auth_repository, "_write_audit", lambda *args: None)

    result = auth_repository.register_staff(
        "new.staff@example.com",
        "SecurePass123!",
        8,
    )

    account_insert = next(
        (query, parameters)
        for query, parameters in cursor.executed
        if "INSERT INTO dbo.Auth_Account" in query
    )
    assert account_insert[1] == (42, "bcrypt-hash")
    assert "password_hash" not in result
    assert "password" not in result
    assert result["dept_id"] == 8
    assert result["dept_name"] == "Water Issues"


def test_staff_registration_rejects_duplicate_email_and_invalid_inputs(monkeypatch):
    from app.repositories import auth_repository

    class Cursor:
        def __init__(self):
            self.results = [(2,), ("existing@example.com",)]
            self.executed = []

        def execute(self, query, parameters=()):
            self.executed.append((query, parameters))

        def fetchone(self):
            return self.results.pop(0)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(auth_repository.db, "transaction", transaction)
    monkeypatch.setattr(auth_repository, "hash_password", lambda password: "unused")

    try:
        auth_repository.register_staff("existing@example.com", "SecurePass123!", 2)
    except ValueError as exc:
        assert str(exc) == "This email is already registered."
    else:
        raise AssertionError("A duplicate Staff email must be rejected.")

    assert not any("INSERT INTO" in query for query, _ in cursor.executed)

    try:
        auth_repository.register_staff("not-an-email", "SecurePass123!", 2)
    except ValueError as exc:
        assert "valid email" in str(exc)
    else:
        raise AssertionError("Invalid official email formats must be rejected.")

    try:
        auth_repository.register_staff("new@example.com", "weak", 2)
    except ValueError as exc:
        assert "at least 8 characters" in str(exc)
    else:
        raise AssertionError("Weak passwords must be rejected.")


def test_staff_profile_updates_only_profile_fields(monkeypatch):
    from app.repositories import auth_repository

    class Cursor:
        executed = None

        def execute(self, query, parameters=()):
            self.executed = (query, parameters)

        def fetchone(self):
            return (42,)

    cursor = Cursor()

    @contextmanager
    def transaction():
        yield cursor

    monkeypatch.setattr(auth_repository.db, "transaction", transaction)
    monkeypatch.setattr(auth_repository, "_write_audit", lambda *args: None)

    updated = auth_repository.update_staff_profile(
        42,
        "New Staff Name",
        "03001234567",
        "Field Officer",
    )

    query, parameters = cursor.executed
    assert "SET full_name = ?, phone = ?, designation = ?" in query
    assert "SET dept_id =" not in query
    assert "SET email =" not in query
    assert parameters[:4] == ("New Staff Name", "03001234567", "Field Officer", 42)
    assert updated["full_name"] == "New Staff Name"


def test_staff_complaint_details_reject_other_departments(monkeypatch):
    row = {
        "complaint_id": 12,
        "citizen_id": 7,
        "staff_id": 4,
        "dept_id": 2,
    }
    monkeypatch.setattr(complaints.db, "fetchone", lambda *args: row)

    try:
        complaints.get_complaint_details(
            12,
            {"role_name": "Staff", "staff_id": 4, "dept_id": 3},
        )
    except PermissionError:
        pass
    else:
        raise AssertionError("Staff must not access another department's complaint.")


def test_staff_department_list_query_is_scoped_to_staff_department(monkeypatch):
    calls = []

    def fetchall(query, parameters=()):
        calls.append((query, parameters))
        return []

    monkeypatch.setattr(complaints.db, "fetchall", fetchall)

    complaints.get_assigned_complaints(staff_id=42, dept_id=8)

    query, parameters = calls[0]
    assert "c.dept_id = ?" in query
    assert "viewer.dept_id = c.dept_id" in query
    assert parameters[:3] == (42, 8, 42)
