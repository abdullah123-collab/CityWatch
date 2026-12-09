"""
CityWatch Account Management Service

Provides safe provisioning and management of Administrator and Staff accounts.

SAFETY & SECURITY RULES:
  1. Passwords are validated for strength and hashed with bcrypt (cost factor 12).
  2. Plaintext passwords are NEVER stored, logged, or returned.
  3. Real accounts are written to dbo.Staff and dbo.Auth_Account ONLY when
     settings.db_enabled is True.
  4. When db_enabled is False, this module NEVER fabricates a false persistence
     claim, but clearly reports the database offline state and prerequisites.
  5. Admin and Staff roles are strictly separated. Public registration of Admin
     accounts is forbidden.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import settings
from app.core.security import hash_password

logger = logging.getLogger(__name__)


def validate_password_strength(password: str) -> None:
    """Validate password meets minimum complexity requirements."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password must be no more than 72 bytes.")
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("Password must contain at least one letter.")
    if not re.search(r"[0-9!@#$%^&*(),.?\":{}|<>\-_]", password):
        raise ValueError("Password must contain at least one number or special character.")


def validate_email_format(email: str) -> str:
    """Validate and normalize email address."""
    clean = email.strip().lower()
    if len(clean) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean):
        raise ValueError("Enter a valid email address of 254 characters or fewer.")
    return clean


def _validate_profile_fields(full_name: str, phone: str, designation: str) -> tuple[str, str, str]:
    full_name = full_name.strip()
    phone = phone.strip()
    designation = designation.strip()
    if not full_name or len(full_name) > 50:
        raise ValueError("Full name must be between 1 and 50 characters.")
    if not re.fullmatch(r"03\d{9}", phone):
        raise ValueError("Enter a valid Pakistani mobile number in 03XXXXXXXXX format.")
    if not designation or len(designation) > 50:
        raise ValueError("Designation must be between 1 and 50 characters.")
    return full_name, phone, designation


def create_admin_account_safe(
    full_name: str,
    email: str,
    phone: str,
    designation: str,
    password: str,
    dept_id: int | None = None,
) -> dict[str, Any]:
    """
    Safely create an Administrator account.

    If database access is configured and enabled:
      Persists the administrator in dbo.Staff and dbo.Auth_Account with role_name='Admin'.
    If database access is unavailable:
      Raises a descriptive RuntimeError explaining the offline state and prerequisites.
      Never claims mock data was saved to SQL Server.
    """
    designation = designation.strip() or "System Administrator"
    full_name, phone, designation = _validate_profile_fields(
        full_name, phone, designation
    )
    email = validate_email_format(email)
    validate_password_strength(password)

    pw_hash = hash_password(password)

    if not settings.db_enabled:
        raise RuntimeError(
            "Database access is currently disabled (DB_ENABLED=false). "
            "Real Admin accounts cannot be saved to SQL Server until database connection "
            "prerequisites are verified:\n"
            "  1. Verify Microsoft SQL Server is running and reachable.\n"
            "  2. Verify dedicated application login and credentials in .env.\n"
            "  3. Verify dbo.Staff, dbo.Department, and dbo.Auth_Account exist.\n"
            "  4. Set DB_ENABLED=true in .env.\n"
            "In the meantime, offline demonstration is available using the configured "
            "demo admin account (admin@citywatch.gov)."
        )

    # Database is enabled: write to real SQL Server tables
    from app.core import database as db

    # Ensure a valid department ID exists
    if dept_id:
        department = db.fetchone(
            "SELECT dept_id FROM dbo.Department WHERE dept_id = ? AND is_active = 1",
            (dept_id,),
        )
    else:
        department = db.fetchone(
            "SELECT TOP 1 dept_id FROM dbo.Department WHERE is_active = 1 ORDER BY dept_id"
        )
    if not department:
        raise ValueError("An active approved department is required to provision an Admin account.")
    resolved_dept_id = department["dept_id"]

    with db.transaction() as cur:
        # Check for existing email in Staff
        cur.execute("SELECT staff_id FROM dbo.Staff WHERE LOWER(email) = ?", (email,))
        if cur.fetchone():
            raise ValueError(f"An account with email '{email}' already exists.")

        # Insert Staff row
        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @NewStaff TABLE (staff_id INT NOT NULL);
            INSERT INTO dbo.Staff (dept_id, full_name, designation, email, phone)
            OUTPUT INSERTED.staff_id INTO @NewStaff
            VALUES (?, ?, ?, ?, ?)
            SELECT staff_id FROM @NewStaff
            """,
            (resolved_dept_id, full_name, designation, email, phone),
        )
        staff_id = cur.fetchone()[0]

        # Insert Auth_Account with Admin role
        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @NewAccount TABLE (account_id INT NOT NULL);
            INSERT INTO dbo.Auth_Account (account_type, staff_id, password_hash, role_name, is_active)
            OUTPUT INSERTED.account_id INTO @NewAccount
            VALUES ('Staff', ?, ?, 'Admin', 1)
            SELECT account_id FROM @NewAccount
            """,
            (staff_id, pw_hash),
        )
        account_id = cur.fetchone()[0]

    try:
        db.execute(
            """
            INSERT INTO dbo.Audit_Log (table_name, operation_type, record_id, action_details, action_by)
            VALUES ('Auth_Account', 'INSERT', ?, ?, 'Admin')
            """,
            (account_id, f"Admin account provisioned: {email}"),
        )
    except Exception as exc:
        logger.warning("Audit write skipped: %s", exc)


    logger.info("Administrator account created in database for %s (staff_id=%s)", email, staff_id)
    return {
        "account_id": account_id,
        "staff_id": staff_id,
        "full_name": full_name,
        "email": email,
        "designation": designation,
        "role_name": "Admin",
        "dept_id": resolved_dept_id,
        "is_saved_in_db": True,
    }


def create_staff_account_safe(
    full_name: str,
    email: str,
    phone: str,
    designation: str,
    dept_id: int,
) -> dict[str, Any]:
    """
    Safely create a Field Staff account.

    If database access is configured and enabled:
      Persists the staff officer in dbo.Staff and dbo.Auth_Account with role_name='Staff'.
    If database access is unavailable:
      Raises a descriptive RuntimeError explaining the offline state and prerequisites.
    """
    designation = designation.strip() or "Field Officer"
    full_name, phone, designation = _validate_profile_fields(
        full_name, phone, designation
    )
    email = validate_email_format(email)

    if not settings.db_enabled:
        raise RuntimeError(
            "Database access is currently disabled (DB_ENABLED=false). "
            "Real Staff accounts cannot be saved to SQL Server until database connection "
            "prerequisites are verified:\n"
            "  1. Verify Microsoft SQL Server is running and reachable.\n"
            "  2. Verify dedicated application login and credentials in .env.\n"
            "  3. Verify dbo.Staff, dbo.Department, and dbo.Auth_Account exist.\n"
            "  4. Set DB_ENABLED=true in .env.\n"
            "In the meantime, offline demonstration is available using the configured "
            "demo staff accounts."
        )

    from app.repositories import admin_repository as ar
    created = ar.create_staff_account(
        full_name=full_name,
        email=email,
        phone=phone,
        designation=designation,
        dept_id=dept_id,
    )
    return {
        **created,
        "designation": designation,
        "role_name": "Staff",
        "dept_id": dept_id,
        "is_saved_in_db": True,
    }


def list_accounts_safe() -> dict[str, Any]:
    """
    List accounts safely without disclosing passwords or hashes.
    Reports database-backed accounts if connected, or demo configuration accounts if offline.
    """
    if settings.db_enabled:
        from app.core import database as db
        rows = db.fetchall(
            """
            SELECT
                a.account_id, a.account_type, a.role_name, a.is_active,
                s.staff_id, s.full_name, s.email, s.designation,
                d.dept_id, d.dept_name
            FROM dbo.Auth_Account AS a
            INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
            LEFT JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE a.account_type = 'Staff'
            ORDER BY a.role_name, s.staff_id
            """
        )
        return {
            "source": "SQL Server Database (dbo.Auth_Account & dbo.Staff)",
            "db_enabled": True,
            "accounts": rows,
        }

    # Offline: report demo accounts with clear demo status
    from app.core.demo_accounts import DEMO_ADMIN_ACCOUNTS, DEMO_STAFF_ACCOUNTS
    demo_accounts = []
    for a in DEMO_ADMIN_ACCOUNTS:
        demo_accounts.append({
            "account_id": a["staff_id"],
            "staff_id": a["staff_id"],
            "full_name": a["full_name"],
            "email": a["email"],
            "designation": a["designation"],
            "dept_id": a["dept_id"],
            "dept_name": a["dept_name"],
            "role_name": a["role_name"],
            "is_active": a["is_active"],
            "source": "[Demo Account — Offline Development Only]",
        })
    for s in DEMO_STAFF_ACCOUNTS:
        demo_accounts.append({
            "account_id": s["staff_id"],
            "staff_id": s["staff_id"],
            "full_name": s["full_name"],
            "email": s["email"],
            "designation": s["designation"],
            "dept_id": s["dept_id"],
            "dept_name": s["dept_name"],
            "role_name": s["role_name"],
            "is_active": s["is_active"],
            "source": "[Demo Account — Offline Development Only]",
        })

    return {
        "source": "Local Demo Configuration (Offline — Not Saved in Database)",
        "db_enabled": False,
        "accounts": demo_accounts,
    }
