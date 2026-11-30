"""
CityWatch — Comprehensive Offline Browser Verification Suite
Tests the complete Citizen, Staff, and Admin portals using real headless browser
automation (Playwright) against the local FastAPI instance on 127.0.0.1:8000.

Rules strictly observed:
- DB_ENABLED=false
- No real SQL connection, scripts, or migrations called
- Localhost only (127.0.0.1:8000)
- Process terminates cleanly after execution
"""
import os
import sys
import time
import subprocess
import urllib.request
import json
from pathlib import Path

# Set up paths
ROOT_DIR = Path(__file__).resolve().parent.parent
PYTHON_APP_DIR = ROOT_DIR / "python_app"
sys.path.insert(0, str(PYTHON_APP_DIR))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from playwright.sync_api import sync_playwright

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:8000"

results = {
    "total": 0,
    "passed": 0,
    "failed": 0,
    "steps": []
}

def log_step(name: str, passed: bool, detail: str = ""):
    results["total"] += 1
    if passed:
        results["passed"] += 1
        status_str = "PASS"
    else:
        results["failed"] += 1
        status_str = "FAIL"
    results["steps"].append({"name": name, "status": status_str, "detail": detail})
    print(f"[{status_str}] {name}: {detail}")


def wait_for_server(url: str, timeout: float = 12.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            req = urllib.request.Request(f"{url}/health")
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode())
                    if data.get("database") == "disabled_pending_approval":
                        return True
        except Exception:
            time.sleep(0.3)
    return False


def run_tests():
    from app.core.config import settings

    # Step 0: Verify Gates
    assert not settings.db_enabled, "Safety violation: db_enabled must be False"
    assert not settings.db_application_identity_verified, "Safety violation: db_application_identity_verified must be False"
    log_step("Safety Gate Verification", True, "DB_ENABLED=false, db_application_identity_verified=false")

    # Start FastAPI server
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PYTHON_APP_DIR)
    env["DB_ENABLED"] = "false"
    env["DEMO_MODE"] = "true"
    env["PORT"] = "8000"
    env["HOST"] = "127.0.0.1"

    print("\n--- Starting FastAPI Local Server (127.0.0.1:8000) ---")
    server_log = open(ROOT_DIR / "server_test.log", "w", encoding="utf-8")
    server_process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "python_app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=server_log,
        stderr=server_log,
        text=True,
    )

    try:
        ready = wait_for_server(BASE_URL, timeout=15.0)
        if not ready:
            log_step("Server Startup", False, "Server did not respond on /health within timeout")
            return
        log_step("Server Startup", True, "FastAPI listening on 127.0.0.1:8000, database=disabled_pending_approval")

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)

            # ════════════════════════════════════════════════════════════════════
            # 1. CITIZEN WORKFLOW
            # ════════════════════════════════════════════════════════════════════
            print("\n--- Executing Citizen Workflow Tests ---")
            citizen_ctx = browser.new_context()
            page = citizen_ctx.new_page()
            page.set_default_timeout(15000)

            # 1.1 Landing page
            page.goto(f"{BASE_URL}/")
            title = page.title()
            body_text = page.inner_text("body")
            assert "CityWatch" in body_text
            log_step("Citizen Landing Page", "Official Municipal" in body_text, f"Title: {title}")

            # 1.2 Registration validation: password mismatch
            page.goto(f"{BASE_URL}/register")
            page.fill('input[name="full_name"]', "Test Citizen")
            page.fill('input[name="email"]', "test@example.com")
            page.fill('input[name="phone"]', "03001234567")
            page.fill('input[name="address"]', "123 Test Street")
            page.fill('input[name="password"]', "Password123!")
            page.fill('input[name="confirm_password"]', "MismatchPass!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            error_text = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Registration Validation (Password Mismatch)", "Passwords do not match" in error_text, error_text.strip())

            # 1.3 Registration validation: short password
            page.fill('input[name="full_name"]', "Test Citizen")
            page.fill('input[name="email"]', "test@example.com")
            page.fill('input[name="phone"]', "03001234567")
            page.fill('input[name="address"]', "123 Test Street")
            page.fill('input[name="password"]', "short")
            page.fill('input[name="confirm_password"]', "short")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            error_text = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Registration Validation (Short Password)", "at least 8 characters" in error_text, error_text.strip())

            # 1.4 Registration validation: invalid phone
            page.fill('input[name="full_name"]', "Test Citizen")
            page.fill('input[name="email"]', "test@example.com")
            page.fill('input[name="phone"]', "invalid-abc")
            page.fill('input[name="address"]', "123 Test Street")
            page.fill('input[name="password"]', "Password123!")
            page.fill('input[name="confirm_password"]', "Password123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            error_text = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Registration Validation (Invalid Phone)", "valid phone number" in error_text, error_text.strip())

            # 1.5 Registration offline honest rejection
            page.fill('input[name="full_name"]', "Test Citizen")
            page.fill('input[name="email"]', "test@example.com")
            page.fill('input[name="phone"]', "03001234567")
            page.fill('input[name="address"]', "123 Test Street")
            page.fill('input[name="password"]', "Password123!")
            page.fill('input[name="confirm_password"]', "Password123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            error_text = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Registration Offline Rejection", "Database not yet connected" in error_text, error_text.strip())

            # 1.6 Citizen login: incorrect credentials
            page.goto(f"{BASE_URL}/login")
            page.fill('input[name="email"]', "ali.ahmed@example.com")
            page.fill('input[name="password"]', "WrongPassword123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            error_text = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Citizen Login (Wrong Password)", "Invalid email or password" in error_text, error_text.strip())

            # 1.7 Citizen login: demo credentials
            page.fill('input[name="email"]', "ali.ahmed@example.com")
            page.fill('input[name="password"]', "Citizen123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            log_step("Citizen Login (Valid Demo)", "/dashboard" in page.url, f"Redirected to: {page.url}")

            # 1.8 Citizen dashboard
            dash_body = page.inner_text("body")
            has_name = "Ali Ahmed (Demo Citizen)" in dash_body
            has_banner = "Database not yet connected" in dash_body and "Demo mode is active" in dash_body
            log_step("Citizen Dashboard Verification", has_name and has_banner, "Rendered name, zero stats, and honest offline banner")

            # 1.9 Citizen navigation: My Reports
            page.click('a[href="/complaints"]')
            page.wait_for_load_state("networkidle")
            complaints_body = page.inner_text("body")
            has_history = "My Complaints History" in complaints_body and "Database not yet connected" in complaints_body
            log_step("Citizen Navigation (Complaints History)", has_history, "Rendered history with offline banner")

            # 1.10 Citizen navigation: Profile
            page.click('a[href="/profile"]')
            page.wait_for_load_state("networkidle")
            profile_body = page.inner_text("body")
            has_profile = "Ali Ahmed (Demo Citizen)" in profile_body and "ali.ahmed@example.com" in profile_body and "03001234567" in profile_body
            log_step("Citizen Navigation (Profile)", has_profile, "Rendered profile details with demo account badge")

            # 1.11 Citizen complaint form rendering
            page.goto(f"{BASE_URL}/complaints/new")
            page.wait_for_load_state("networkidle")
            form_body = page.inner_text("body")
            has_form = "Report a Municipal Issue" in form_body and "Incident Location" in form_body
            dept_count = page.locator('select[name="dept_id"] option').count()
            log_step("Citizen Complaint Form Render", has_form and dept_count > 0, f"Form rendered with {dept_count} departments available")

            # 1.12 Citizen complaint submission offline rejection
            page.select_option('select[name="dept_id"]', index=0)
            page.fill('input[name="category"]', "Road Repair")
            page.fill('input[name="title"]', "Dangerous Pothole on Main Avenue")
            page.select_option('select[name="priority"]', "High")
            page.fill('textarea[name="description"]', "Large pothole causing traffic slowdown near block 3.")
            page.fill('input[name="area_name"]', "Block 3, Gulberg")
            page.fill('input[name="city"]', "Lahore")
            page.fill('input[name="district"]', "Central")
            page.fill('input[name="pincode"]', "54000")
            page.locator('#complaintForm button[type="submit"]').click()
            page.wait_for_load_state("networkidle")
            submit_error = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            has_rejection = "Database not yet connected" in submit_error
            log_step("Citizen Complaint Creation Offline Rejection", has_rejection, submit_error.strip())

            # 1.13 Direct attachment access (authenticated citizen)
            att_resp = citizen_ctx.request.get(f"{BASE_URL}/complaints/1/attachments/1")
            log_step("Authenticated Attachment Access", att_resp.status == 503, f"Status: {att_resp.status} (Database not connected)")

            # 1.14 Direct attachment access (unauthenticated)
            unauth_ctx = browser.new_context()
            unauth_resp = unauth_ctx.request.get(f"{BASE_URL}/complaints/1/attachments/1", max_redirects=0)
            log_step("Unauthenticated Attachment Protection", unauth_resp.status == 303, f"Status: {unauth_resp.status} (Redirects to /login)")
            unauth_ctx.close()

            # 1.15 Public upload access rejection
            pub_resp = citizen_ctx.request.get(f"{BASE_URL}/uploads/test.png")
            log_step("Public Upload Static Mounting Disabled", pub_resp.status == 404, f"Status: {pub_resp.status} (Not exposed)")

            # 1.16 CSRF rejection on state-changing POST
            csrf_resp = citizen_ctx.request.post(
                f"{BASE_URL}/complaints/new",
                data={
                    "dept_id": "1",
                    "title": "CSRF Attack Attempt",
                    "description": "Attempting forge",
                    "category": "Test",
                    "area_name": "Sector 1",
                    "city": "Metropolis",
                    "district": "Central",
                    "pincode": "44000",
                    "csrf_token": "INVALID_TOKEN_VALUE_XYZ"
                }
            )
            log_step("CSRF Protection Enforcement", csrf_resp.status == 403, f"Status: {csrf_resp.status} (Rejected forged POST)")

            # 1.17 Citizen logout
            # Use the navbar Sign Out form button
            sign_out_btn = page.locator('form[action="/logout"] button[type="submit"]')
            sign_out_btn.click()
            page.wait_for_load_state("networkidle")
            log_step("Citizen Logout Action", "/login" in page.url or page.url.endswith("/"), f"Redirected to: {page.url}")

            # 1.17 Verify session invalidated
            page.goto(f"{BASE_URL}/dashboard")
            page.wait_for_load_state("networkidle")
            log_step("Citizen Post-Logout Protection", "/login" in page.url, f"Protected route redirected to: {page.url}")

            citizen_ctx.close()

            # ════════════════════════════════════════════════════════════════════
            # 2. STAFF WORKFLOW
            # ════════════════════════════════════════════════════════════════════
            print("\n--- Executing Staff Workflow Tests ---")
            staff_ctx = browser.new_context()
            page = staff_ctx.new_page()
            page.set_default_timeout(15000)

            # 2.1 Staff login page render
            page.goto(f"{BASE_URL}/staff/login")
            page_text = page.inner_text("body")
            has_staff_login = "Staff Portal Sign In" in page_text and "Assigned Department" in page_text
            log_step("Staff Login Page Render", has_staff_login, "Rendered staff login form and demo accounts guide")

            # 2.2 Cross-department login rejection
            page.select_option('select[name="dept_id"]', value="2") # Roads Dept
            page.fill('input[name="identifier"]', "1") # Sanitation Officer
            page.fill('input[name="password"]', "StaffPass123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            staff_err = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Staff Cross-Department Rejection", "Invalid credentials or department selection" in staff_err, staff_err.strip())

            # 2.3 Wrong password rejection
            page.select_option('select[name="dept_id"]', value="1") # Sanitation Dept
            page.fill('input[name="identifier"]', "1")
            page.fill('input[name="password"]', "WrongStaffPass!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            staff_err = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Staff Wrong Password Rejection", "Invalid credentials or department selection" in staff_err, staff_err.strip())

            # 2.4 Valid staff login
            page.select_option('select[name="dept_id"]', value="1")
            page.fill('input[name="identifier"]', "ahmed.staff@example.com")
            page.fill('input[name="password"]', "StaffPass123!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            log_step("Staff Valid Login", "/staff/dashboard" in page.url, f"Redirected to: {page.url}")

            # 2.5 Staff dashboard verification
            dash_text = page.inner_text("body")
            has_officer = "Ahmed Khan (Demo Officer)" in dash_text
            has_dept = "Sanitation Department" in dash_text
            has_staff_banner = "Database not yet connected" in dash_text and "Demo mode active" in dash_text
            log_step("Staff Dashboard Verification", has_officer and has_dept and has_staff_banner, "Rendered officer name, department badge, and offline banner")

            # 2.6 Staff navigation: Assigned Cases
            page.click('a[href="/staff/complaints"]')
            page.wait_for_load_state("networkidle")
            assigned_text = page.inner_text("body")
            has_assigned = ("Assigned Complaints" in assigned_text or "Assigned Cases" in assigned_text) and "Database not yet connected" in assigned_text
            log_step("Staff Navigation (Assigned Cases)", has_assigned, "Rendered assigned cases view with offline banner")

            # 2.7 Staff navigation: Profile
            page.click('a[href="/staff/profile"]')
            page.wait_for_load_state("networkidle")
            profile_text = page.inner_text("body")
            has_staff_prof = "Senior Sanitation Inspector" in profile_text and "ahmed.staff@example.com" in profile_text
            log_step("Staff Navigation (Profile)", has_staff_prof, "Rendered staff designation and official credentials")

            # 2.8 Staff status update rejection offline
            # Attempt status update POST with valid CSRF
            csrf_val = page.locator('input[name="csrf_token"]').first.get_attribute('value')
            stat_resp = staff_ctx.request.post(
                f"{BASE_URL}/staff/complaints/1/status",
                form={
                    "new_status": "In Progress",
                    "remarks": "Officer starting work",
                    "csrf_token": csrf_val or ""
                }
            )
            # Should redirect to complaint or dashboard with error "Database not connected."
            log_step("Staff Action Offline Rejection", stat_resp.status in (200, 303) and ("Database not" in stat_resp.text() or "Database+not" in stat_resp.headers.get("location", "")), "Rejection confirmed")

            # 2.9 Staff logout
            page.locator('nav form[action="/staff/logout"] button[type="submit"]').click()
            page.wait_for_load_state("networkidle")
            log_step("Staff Logout Action", "/staff/login" in page.url, f"Redirected to: {page.url}")

            # 2.10 Verify staff protected route
            page.goto(f"{BASE_URL}/staff/dashboard")
            page.wait_for_load_state("networkidle")
            log_step("Staff Post-Logout Protection", "/staff/login" in page.url, f"Protected route redirected to: {page.url}")

            staff_ctx.close()

            # ════════════════════════════════════════════════════════════════════
            # 3. ADMIN WORKFLOW
            # ════════════════════════════════════════════════════════════════════
            print("\n--- Executing Admin Workflow Tests ---")
            admin_ctx = browser.new_context()
            page = admin_ctx.new_page()
            page.set_default_timeout(15000)

            # 3.1 Admin login page render
            page.goto(f"{BASE_URL}/admin/login")
            admin_login_text = page.inner_text("body")
            has_admin_login = "Admin Command Center" in admin_login_text and "admin@citywatch.gov" in admin_login_text
            log_step("Admin Login Page Render", has_admin_login, "Rendered admin command center sign-in form")

            # 3.2 Wrong password rejection
            page.fill('input[name="email"]', "admin@citywatch.gov")
            page.fill('input[name="password"]', "WrongAdminPassword!")
            page.click('button[type="submit"]')
            page.wait_for_load_state("networkidle")
            admin_err = page.locator(".alert-danger").inner_text() if page.locator(".alert-danger").count() > 0 else ""
            log_step("Admin Wrong Password Rejection", "Invalid credentials" in admin_err, admin_err.strip())

            # 3.3 Valid admin login
            page.fill('input[name="email"]', "admin@citywatch.gov")
            page.fill('input[name="password"]', "AdminPass123!")
            page.locator('form[action="/admin/login"] button[type="submit"]').click()
            page.wait_for_load_state("networkidle")
            log_step("Admin Valid Login", "/admin/dashboard" in page.url, f"Redirected to: {page.url}")

            # 3.4 Admin dashboard verification
            dash_text = page.inner_text("body")
            has_dashboard = "CityWatch Command Dashboard" in dash_text and "Database not yet connected" in dash_text
            log_step("Admin Dashboard Verification", has_dashboard, "Rendered executive oversight metrics and offline banner")

            # 3.5 Admin navigation: Complaints
            page.locator('nav a[href="/admin/complaints"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Complaints)", ("Complaints Registry" in text or "Complaints" in text) and "Database not yet connected" in text, "Verified complaints view with offline banner")

            # 3.6 Admin navigation: Staff
            page.locator('nav a[href="/admin/staff"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Staff Directory)", "Active Officer Directory" in text and "Database not yet connected" in text, "Verified staff view with offline banner")

            # 3.7 Admin navigation: Citizens
            page.locator('nav a[href="/admin/citizens"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Citizens Directory)", ("Registered Citizens" in text or "Citizens" in text) and "Database not yet connected" in text, "Verified citizen directory with offline banner")

            # 3.8 Admin navigation: Departments
            page.locator('nav a[href="/admin/departments"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Departments)", "Active Department Registry" in text and "Database not yet connected" in text, "Verified departments view with demo departments")

            # 3.9 Admin navigation: Feedback
            page.locator('nav a[href="/admin/feedback"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Feedback)", ("Resolution Feedback" in text or "Feedback" in text) and "Database not yet connected" in text, "Verified feedback view with offline banner")

            # 3.10 Admin navigation: Audit Logs
            page.locator('nav a[href="/admin/audit-logs"]').click()
            page.wait_for_load_state("networkidle")
            text = page.inner_text("body")
            log_step("Admin Navigation (Audit Logs)", ("Audit Logs" in text or "Audit Trail" in text) and "Database not yet connected" in text, "Verified audit log view with offline banner")

            # 3.11 Admin offline action rejection (create staff)
            csrf_val = page.locator('input[name="csrf_token"]').first.get_attribute('value')
            staff_create_resp = admin_ctx.request.post(
                f"{BASE_URL}/admin/staff",
                form={
                    "full_name": "New Officer",
                    "email": "new.officer@citywatch.gov",
                    "phone": "03009999999",
                    "designation": "Inspector",
                    "dept_id": "1",
                    "role_name": "Staff",
                    "password": "Password123!",
                    "csrf_token": csrf_val or ""
                }
            )
            log_step("Admin Action Offline Rejection", staff_create_resp.status in (200, 303) and ("Database not" in staff_create_resp.text() or "Database+not" in staff_create_resp.headers.get("location", "")), "Rejection confirmed")

            # 3.12 Admin logout
            page.locator('nav form[action="/admin/logout"] button[type="submit"]').click()
            page.wait_for_load_state("networkidle")
            log_step("Admin Logout Action", "/admin/login" in page.url, f"Redirected to: {page.url}")

            # 3.13 Verify admin protected route
            page.goto(f"{BASE_URL}/admin/dashboard")
            page.wait_for_load_state("networkidle")
            log_step("Admin Post-Logout Protection", "/admin/login" in page.url, f"Protected route redirected to: {page.url}")

            admin_ctx.close()
            browser.close()

    finally:
        print("\n--- Stopping FastAPI Local Server ---")
        server_process.terminate()
        try:
            server_process.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            server_process.kill()
            server_process.wait()
        server_log.close()
        print("Server process stopped cleanly.")

    print("\n" + "=" * 70)
    print(f"BROWSER VERIFICATION SUMMARY: {results['passed']}/{results['total']} PASSED ({results['failed']} failed)")
    print("=" * 70)
    
    # Write results summary to a JSON file for the report
    results_path = ROOT_DIR / "browser_verification_results.json"
    results_path.write_text(json.dumps(results, indent=2))
    print(f"Results recorded at: {results_path}")

    if results["failed"] > 0:
        sys.exit(1)

if __name__ == "__main__":
    run_tests()
