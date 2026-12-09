"""
Auth repository for CityWatch Python application.

Implements the SQL authentication queries against Database/01_Database_Schema.sql.

Tables used:
  dbo.Auth_Account (account_id, account_type, citizen_id, staff_id,
                    password_hash, role_name, is_active, password_reset_required)
  dbo.Citizen      (citizen_id, full_name, email, phone, address)
  dbo.Staff        (staff_id, dept_id, full_name, designation, email, phone,
                    joined_at, active_cases)
  dbo.Department   (dept_id, dept_name, category)
  dbo.Auth_Session (session_id, account_id, token_hash, created_at,
                    expires_at, revoked_at)
  dbo.Audit_Log    (log_id, operation_type, table_name, record_id,
                    action_details, action_by, logged_at)
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from app.core import database as db
from app.core.account_manager import validate_email_format, validate_password_strength
from app.core.departments import DEPARTMENT_CATEGORIES
from app.core.security import hash_password, verify_password

logger = logging.getLogger(__name__)


# ── Internal helpers ───────────────────────────────────────────────────────────

def _hash_token(token: str) -> bytes:
    """SHA-256 the session token for storage (mirrors Express implementation)."""
    return hashlib.sha256(token.encode("utf-8")).digest()


def _write_audit(op: str, table: str, record_id: int | None, msg: str, actor: str = "System") -> None:
    action_type = "INSERT"
    if op.upper() in ("UPDATE", "MODIFY", "STATUS_CHANGE"):
        action_type = "UPDATE"
    elif op.upper() in ("DELETE", "REMOVE"):
        action_type = "DELETE"
    elif op.upper() == "LOGIN":
        action_type = "LOGIN"
    elif op.upper() in ("INSERT", "REGISTER", "CREATE", "PROVISION"):
        action_type = "INSERT"
    else:
        return

    try:
        db.execute(
            """
            INSERT INTO dbo.Audit_Log (table_name, operation_type, record_id, action_details, action_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (table, action_type, record_id, msg, actor),
        )
    except Exception as exc:
        logger.warning("Audit log write failed: %s", exc)




# ── Citizen auth ───────────────────────────────────────────────────────────────

def is_email_registered(email: str) -> bool:
    """
    Check if an email address is already registered in dbo.Citizen.
    Returns True if registered, False otherwise.
    """
    clean_email = email.strip().lower()
    row = db.fetchone(
        "SELECT TOP 1 citizen_id FROM dbo.Citizen WHERE LOWER(email) = ?",
        (clean_email,),
    )
    return row is not None


def register_citizen(
    full_name: str,
    email: str,
    phone: str,
    address: str | None,
    password: str,
) -> dict[str, Any]:
    """
    Register a new citizen and create an Auth_Account row.
    Mirrors authService.registerCitizen.
    Returns the public user dict (no password hash).
    """
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    clean_phone = phone.strip()
    clean_address = address.strip() if address else None
    if not clean_name or len(clean_name) > 50:
        raise ValueError("Full name must be between 1 and 50 characters.")
    if len(clean_email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean_email):
        raise ValueError("Enter a valid email address of 254 characters or fewer.")
    if not re.fullmatch(r"03\d{9}", clean_phone):
        raise ValueError("Enter a valid Pakistani mobile number in 03XXXXXXXXX format.")
    if clean_address and len(clean_address) > 255:
        raise ValueError("Address must not exceed 255 characters.")

    # Enforce email uniqueness check before insertion
    if is_email_registered(clean_email):
        raise ValueError("This email is already registered. Please use another email or log in.")

    pw_hash = hash_password(password)

    with db.transaction() as cur:
        # Insert Citizen
        cur.execute(
            """
            INSERT INTO dbo.Citizen (full_name, email, phone, address)
            OUTPUT INSERTED.citizen_id
            VALUES (?, ?, ?, ?)
            """,
            (clean_name, clean_email, clean_phone, clean_address),
        )
        row = cur.fetchone()
        citizen_id = row[0]

        # Insert Auth_Account
        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @NewAccount TABLE (account_id INT NOT NULL);
            INSERT INTO dbo.Auth_Account (account_type, citizen_id, password_hash, role_name, is_active)
            OUTPUT INSERTED.account_id INTO @NewAccount
            VALUES ('Citizen', ?, ?, 'Citizen', 1)
            SELECT account_id FROM @NewAccount
            """,
            (citizen_id, pw_hash),
        )
        row = cur.fetchone()
        account_id = row[0]

    _write_audit("REGISTER", "Citizen", citizen_id, f"Citizen registered: {clean_email}")

    return {
        "account_id": account_id,
        "citizen_id": citizen_id,
        "full_name": clean_name,
        "email": clean_email,
        "phone": clean_phone,
        "address": clean_address,
        "role_name": "Citizen",
        "account_type": "Citizen",
    }


def login_citizen(email: str, password: str) -> dict[str, Any] | None:
    """
    Verify citizen credentials.
    Returns the user dict on success, None if credentials invalid.
    Raises ValueError for account-level errors (deactivated, no password).
    """
    row = db.fetchone(
        """
        SELECT TOP 1
            a.account_id, a.password_hash, a.is_active,
            c.citizen_id, c.full_name, c.email, c.phone, c.address
        FROM dbo.Auth_Account AS a
        INNER JOIN dbo.Citizen AS c ON c.citizen_id = a.citizen_id
        WHERE c.email = ? AND a.account_type = 'Citizen'
        """,
        (email.strip().lower(),),
    )
    if not row:
        return None

    if not row["is_active"]:
        raise ValueError("This account has been deactivated. Please contact support.")

    if not row["password_hash"]:
        raise ValueError(
            "This account has no password set. Use the registration flow to create one."
        )

    if not verify_password(password, row["password_hash"]):
        return None

    _write_audit("LOGIN", "Auth_Account", row["account_id"], f"Citizen login: {email}")

    return {
        "account_id": row["account_id"],
        "citizen_id": row["citizen_id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "phone": row["phone"],
        "address": row["address"],
        "role_name": "Citizen",
        "account_type": "Citizen",
    }


# ── Staff auth ─────────────────────────────────────────────────────────────────

def login_staff(
    identifier: str,
    password: str,
    dept_id: int | None = None,
) -> dict[str, Any] | None:
    """
    Verify staff/admin credentials against SQL Server.
    Supports Staff ID (numeric) or Email identifier.
    Optionally validates that the staff member belongs to dept_id.
    Returns user dict on success, None on invalid credentials or department mismatch.
    """
    clean_id = identifier.strip()
    is_numeric = clean_id.isdigit()
    department_parameters = ", ".join("?" for _ in DEPARTMENT_CATEGORIES)

    if is_numeric:
        row = db.fetchone(
            f"""
            SELECT TOP 1
                a.account_id, a.password_hash, a.role_name, a.is_active,
                a.password_reset_required,
                s.staff_id, s.full_name, s.email, s.designation, s.active_cases,
                d.dept_id, d.dept_name
            FROM dbo.Auth_Account AS a
            INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE (s.staff_id = ? OR LOWER(s.email) = ?)
              AND a.account_type = 'Staff'
              AND d.is_active = 1
              AND d.dept_name = d.category
              AND d.category IN ({department_parameters})
            """,
            (int(clean_id), clean_id.lower(), *DEPARTMENT_CATEGORIES),
        )
    else:
        row = db.fetchone(
            f"""
            SELECT TOP 1
                a.account_id, a.password_hash, a.role_name, a.is_active,
                a.password_reset_required,
                s.staff_id, s.full_name, s.email, s.designation, s.active_cases,
                d.dept_id, d.dept_name
            FROM dbo.Auth_Account AS a
            INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE LOWER(s.email) = ?
              AND a.account_type = 'Staff'
              AND d.is_active = 1
              AND d.dept_name = d.category
              AND d.category IN ({department_parameters})
            """,
            (clean_id.lower(), *DEPARTMENT_CATEGORIES),
        )

    if not row:
        return None

    if not row.get("is_active"):
        return None

    if not row.get("password_hash"):
        return None

    if not verify_password(password, row["password_hash"]):
        return None

    # Department validation: verify staff belongs to selected department
    if dept_id is not None:
        if row.get("dept_id") != int(dept_id):
            return None

    _write_audit(
        "LOGIN", "Staff", row["staff_id"],
        f"Staff login: {clean_id} ({row['role_name']})"
    )

    return {
        "account_id": row["account_id"],
        "staff_id": row["staff_id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "designation": row["designation"],
        "active_cases": row["active_cases"],
        "dept_id": row["dept_id"],
        "dept_name": row["dept_name"],
        "role_name": row["role_name"],
        "account_type": "Staff",
        "password_reset_required": bool(row.get("password_reset_required")),
        "is_demo": False,
        "account_source": "sql_server",
    }


def register_staff(email: str, password: str, dept_id: int) -> dict[str, Any]:
    """Create a Staff profile shell and linked bcrypt-backed account atomically."""
    email = validate_email_format(email)
    validate_password_strength(password)
    if not isinstance(dept_id, int) or dept_id <= 0:
        raise ValueError("Select one of the five approved departments.")

    with db.transaction() as cur:
        cur.execute(
            """
            SELECT dept_id
            FROM dbo.Department WITH (UPDLOCK, HOLDLOCK)
            WHERE dept_id = ?
              AND is_active = 1
              AND dept_name = category
              AND category IN (?, ?, ?, ?, ?)
            """,
            (dept_id, *DEPARTMENT_CATEGORIES),
        )
        department = cur.fetchone()
        if department is None:
            raise ValueError("Select one of the five approved departments.")

        cur.execute(
            """
            SELECT TOP 1 email
            FROM dbo.Staff WITH (UPDLOCK, HOLDLOCK)
            WHERE LOWER(email) = ?
            UNION ALL
            SELECT TOP 1 email
            FROM dbo.Citizen WITH (UPDLOCK, HOLDLOCK)
            WHERE LOWER(email) = ?
            """,
            (email, email),
        )
        if cur.fetchone() is not None:
            raise ValueError("This email is already registered.")

        cur.execute(
            """
            SELECT COUNT(*)
            FROM dbo.Staff AS s WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
            WHERE s.dept_id = ?
              AND a.account_type = 'Staff'
              AND a.role_name = 'Staff'
              AND a.is_active = 1
            """,
            (dept_id,),
        )
        if cur.fetchone()[0] >= 2:
            raise ValueError("This department already has two active staff accounts.")

        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @NewStaff TABLE (staff_id INT NOT NULL);
            INSERT INTO dbo.Staff (dept_id, email)
            OUTPUT INSERTED.staff_id INTO @NewStaff
            VALUES (?, ?);
            SELECT staff_id FROM @NewStaff
            """,
            (dept_id, email),
        )
        staff_id = cur.fetchone()[0]

        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @NewAccount TABLE (account_id INT NOT NULL);
            INSERT INTO dbo.Auth_Account
                (account_type, staff_id, password_hash, role_name, is_active, password_reset_required)
            OUTPUT INSERTED.account_id INTO @NewAccount
            VALUES ('Staff', ?, ?, 'Staff', 1, 0);
            SELECT account_id FROM @NewAccount
            """,
            (staff_id, hash_password(password)),
        )
        account_id = cur.fetchone()[0]

        cur.execute(
            "SELECT dept_name FROM dbo.Department WHERE dept_id = ?",
            (dept_id,),
        )
        dept_name = cur.fetchone()[0]

    _write_audit("REGISTER", "Staff", staff_id, f"Staff registered: {email}")
    return {
        "account_id": account_id,
        "staff_id": staff_id,
        "email": email,
        "dept_id": dept_id,
        "dept_name": dept_name,
        "role_name": "Staff",
        "account_type": "Staff",
        "password_reset_required": False,
        "is_demo": False,
        "account_source": "sql_server",
    }


def get_staff_profile(staff_id: int) -> dict[str, Any] | None:
    return db.fetchone(
        """
        SELECT s.staff_id, s.full_name, s.designation, s.email, s.phone,
               s.dept_id, d.dept_name, s.active_cases
        FROM dbo.Staff AS s
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        WHERE s.staff_id = ?
          AND d.is_active = 1
          AND d.dept_name = d.category
          AND d.category IN (?, ?, ?, ?, ?)
        """,
        (staff_id, *DEPARTMENT_CATEGORIES),
    )


def update_staff_profile(
    staff_id: int,
    full_name: str,
    phone: str | None,
    designation: str,
) -> dict[str, Any]:
    clean_name = full_name.strip()
    clean_phone = phone.strip() if phone else None
    clean_designation = designation.strip()
    if not clean_name or len(clean_name) > 50:
        raise ValueError("Full name must be between 1 and 50 characters.")
    if clean_phone and not re.fullmatch(r"03\d{9}", clean_phone):
        raise ValueError("Enter a valid Pakistani mobile number in 03XXXXXXXXX format.")
    if not clean_designation or len(clean_designation) > 50:
        raise ValueError("Designation must be between 1 and 50 characters.")

    with db.transaction() as cur:
        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @UpdatedStaff TABLE (staff_id INT NOT NULL);
            UPDATE s
            SET full_name = ?, phone = ?, designation = ?
            OUTPUT INSERTED.staff_id INTO @UpdatedStaff
            FROM dbo.Staff AS s
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE s.staff_id = ?
              AND d.is_active = 1
              AND d.dept_name = d.category
              AND d.category IN (?, ?, ?, ?, ?);
            SELECT staff_id FROM @UpdatedStaff
            """,
            (
                clean_name,
                clean_phone,
                clean_designation,
                staff_id,
                *DEPARTMENT_CATEGORIES,
            ),
        )
        if cur.fetchone() is None:
            raise ValueError("The staff profile could not be found.")

    _write_audit("UPDATE", "Staff", staff_id, "Staff profile updated.")
    return {
        "staff_id": staff_id,
        "full_name": clean_name,
        "phone": clean_phone,
        "designation": clean_designation,
    }


def change_staff_password(
    staff_id: int,
    password: str,
    current_password: str | None = None,
) -> None:
    validate_password_strength(password)
    with db.transaction() as cur:
        cur.execute(
            """
            SELECT account_id, password_hash
                 , password_reset_required
            FROM dbo.Auth_Account WITH (UPDLOCK, HOLDLOCK)
            WHERE staff_id = ?
              AND account_type = 'Staff'
              AND role_name IN ('Staff', 'Admin')
              AND is_active = 1
            """,
            (staff_id,),
        )
        current_account = cur.fetchone()
        if current_account is None:
            raise ValueError("An active staff account was not found.")
        if not current_account[2] and (
            not current_password
            or not verify_password(current_password, current_account[1])
        ):
            raise ValueError("Enter your current password correctly.")
        if verify_password(password, current_account[1]):
            raise ValueError("Choose a password different from your current password.")

        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @UpdatedAccount TABLE (account_id INT NOT NULL);
            UPDATE dbo.Auth_Account
            SET password_hash = ?, password_reset_required = 0
            OUTPUT INSERTED.account_id INTO @UpdatedAccount
            WHERE account_id = ?
              AND account_type = 'Staff'
              AND role_name IN ('Staff', 'Admin')
              AND is_active = 1
            SELECT account_id FROM @UpdatedAccount
            """,
            (hash_password(password), current_account[0]),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError("An active staff account was not found.")

    _write_audit(
        "UPDATE",
        "Auth_Account",
        row[0],
        f"Password changed for staff ID {staff_id}.",
    )


def get_staff_account_state(account_id: int, staff_id: int) -> dict[str, Any] | None:
    return db.fetchone(
        """
        SELECT a.is_active, a.password_reset_required, a.role_name,
               s.dept_id, d.dept_name
        FROM dbo.Auth_Account AS a
        INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        WHERE a.account_id = ?
          AND a.staff_id = ?
          AND a.account_type = 'Staff'
          AND d.is_active = 1
          AND d.dept_name = d.category
          AND d.category IN (?, ?, ?, ?, ?)
        """,
        (account_id, staff_id, *DEPARTMENT_CATEGORIES),
    )



# ── Token / session lookup (for SQL-backed sessions) ──────────────────────────

def get_user_from_token(token: str) -> dict[str, Any] | None:
    """
    Look up the session token in Auth_Session and return the full user dict.
    This mirrors the Express getUserFromToken function.
    Used only when db_enabled=true (SQL-backed sessions).
    """
    token_hash = _hash_token(token)
    row = db.fetchone(
        """
        SELECT
            sess.account_id, acc.role_name, acc.account_type, acc.is_active,
            acc.citizen_id, acc.staff_id
        FROM dbo.Auth_Session AS sess
        INNER JOIN dbo.Auth_Account AS acc ON acc.account_id = sess.account_id
        WHERE sess.token_hash = ?
          AND sess.revoked_at IS NULL
          AND sess.expires_at > CURRENT_TIMESTAMP
        """,
        (token_hash,),
    )
    if not row or not row["is_active"]:
        return None

    if row["account_type"] == "Citizen":
        citizen = db.fetchone(
            "SELECT citizen_id, full_name, email, phone, address FROM dbo.Citizen WHERE citizen_id = ?",
            (row["citizen_id"],),
        )
        if not citizen:
            return None
        return {
            "account_id": row["account_id"],
            "citizen_id": citizen["citizen_id"],
            "full_name": citizen["full_name"],
            "email": citizen["email"],
            "phone": citizen["phone"],
            "address": citizen["address"],
            "role_name": row["role_name"],
            "account_type": "Citizen",
        }
    else:
        staff = db.fetchone(
            """
            SELECT s.staff_id, s.full_name, s.email, s.designation, s.active_cases,
                   d.dept_id, d.dept_name
            FROM dbo.Staff AS s
            LEFT JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE s.staff_id = ?
            """,
            (row["staff_id"],),
        )
        if not staff:
            return None
        return {
            "account_id": row["account_id"],
            "staff_id": staff["staff_id"],
            "full_name": staff["full_name"],
            "email": staff["email"],
            "designation": staff["designation"],
            "active_cases": staff["active_cases"],
            "dept_id": staff["dept_id"],
            "dept_name": staff["dept_name"],
            "role_name": row["role_name"],
            "account_type": "Staff",
        }
