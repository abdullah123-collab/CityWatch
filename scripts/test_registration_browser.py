import time
from playwright.sync_api import sync_playwright

def run_browser_verification():
    with sync_playwright() as p:
        CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)
        page = browser.new_page()

        # 1. Test Password Mismatch
        page.goto("http://127.0.0.1:8000/register")
        page.fill('input[name="full_name"]', "Farhan Tariq")
        page.fill('input[name="email"]', "farhan@example.com")
        page.fill('input[name="phone"]', "03001234567")
        page.fill('input[name="address"]', "123 Test Street")
        page.fill('input[name="password"]', "Password123!")
        page.fill('input[name="confirm_password"]', "MismatchPass!")
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

        error_text = page.locator(".alert-danger").inner_text()
        assert "Passwords do not match." in error_text, f"Unexpected error: {error_text}"
        assert page.input_value('input[name="full_name"]') == "Farhan Tariq"
        assert page.input_value('input[name="email"]') == "farhan@example.com"
        assert page.input_value('input[name="phone"]') == "03001234567"
        assert page.input_value('input[name="address"]') == "123 Test Street"
        assert page.input_value('input[name="password"]') == ""
        assert page.input_value('input[name="confirm_password"]') == ""
        print("PASS: Password mismatch clears only passwords and preserves other fields.")

        # 2. Test Existing Email
        page.fill('input[name="email"]', "ali.ahmed@example.com")
        page.fill('input[name="password"]', "Password123!")
        page.fill('input[name="confirm_password"]', "Password123!")
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

        error_text = page.locator(".alert-danger").inner_text()
        assert "This email is already registered. Please use another email or log in." in error_text, f"Unexpected: {error_text}"
        assert page.input_value('input[name="full_name"]') == "Farhan Tariq"
        assert page.input_value('input[name="email"]') == "ali.ahmed@example.com"
        assert page.input_value('input[name="password"]') == ""
        print("PASS: Existing email displays correct message and preserves fields.")

        # 3. Test Missing Field Validation (server-side)
        page.fill('input[name="full_name"]', "")
        page.fill('input[name="email"]', "unique_missing@example.com")
        page.fill('input[name="password"]', "Password123!")
        page.fill('input[name="confirm_password"]', "Password123!")
        page.evaluate('document.getElementById("full_name").removeAttribute("required")')
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

        error_text = page.locator(".alert-danger").inner_text()
        assert "Full name is required." in error_text, f"Unexpected: {error_text}"
        assert page.input_value('input[name="email"]') == "unique_missing@example.com"
        print("PASS: Missing field shows specific message and preserves remaining fields.")

        # 4. Test Valid Unique Registration
        ts = int(time.time() * 1000)
        new_email = f"playwright_citizen_{ts}@citywatch.test"
        page.fill('input[name="full_name"]', "Playwright Citizen")
        page.fill('input[name="email"]', new_email)
        page.fill('input[name="phone"]', "03001234567")
        page.fill('input[name="address"]', "Sector F-8, Islamabad")
        page.fill('input[name="password"]', "PlaywrightPass123!")
        page.fill('input[name="confirm_password"]', "PlaywrightPass123!")
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

        assert "/dashboard" in page.url, f"Expected dashboard URL, got: {page.url}"
        print("PASS: Registration with valid unique details succeeds and redirects to dashboard.")

        # 5. Test Logout and Login with newly registered credentials
        page.click('button:has-text("Sign Out")')
        page.wait_for_load_state("networkidle")
        assert "/login" in page.url

        page.fill('input[name="email"]', new_email)
        page.fill('input[name="password"]', "PlaywrightPass123!")
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")
        assert "/dashboard" in page.url
        print("PASS: Newly registered citizen successfully logs in through the login flow.")

        # 6. Verify duplicate registration attempt with that email
        page.click('button:has-text("Sign Out")')
        page.wait_for_load_state("networkidle")
        page.goto("http://127.0.0.1:8000/register")
        page.fill('input[name="full_name"]', "Duplicate Citizen")
        page.fill('input[name="email"]', new_email)
        page.fill('input[name="phone"]', "03009999999")
        page.fill('input[name="password"]', "PlaywrightPass123!")
        page.fill('input[name="confirm_password"]', "PlaywrightPass123!")
        page.click('button[type="submit"]')
        page.wait_for_load_state("networkidle")

        error_text = page.locator(".alert-danger").inner_text()
        assert "This email is already registered. Please use another email or log in." in error_text
        assert page.input_value('input[name="full_name"]') == "Duplicate Citizen"
        assert page.input_value('input[name="email"]') == new_email
        print("PASS: Duplicate registration with newly registered citizen is prevented by backend.")

        browser.close()
        print("\nALL REAL-BROWSER SCENARIOS VERIFIED AND PASSED!")

if __name__ == "__main__":
    run_browser_verification()
