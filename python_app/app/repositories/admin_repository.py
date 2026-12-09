"""Admin repository for CityWatch, using Database/01_Database_Schema.sql."""
from __future__ import annotations

import logging
import re
import secrets
from typing import Any

import bcrypt as _bcrypt

from app.core import database as db
from app.core.departments import DEPARTMENT_CATEGORIES
from app.core.security import hash_password

logger = logging.getLogger(__name__)


def _write_audit(op: str, table: str, record_id: int | None, msg: str, actor: str = "Admin") -> None:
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
        logger.warning("Audit write failed: %s", exc)




def get_admin_dashboard() -> dict[str, Any]:
    comp = db.fetchone(
        """
        SELECT
            COUNT(*) AS total_complaints,
            SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END) AS in_progress,
            SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved,
            SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected
        FROM dbo.Complaint
        """
    ) or {}
    pending = db.fetchone(
        "SELECT COUNT(*) AS pending FROM dbo.vw_PendingComplaints"
    ) or {}

    citizens = db.fetchone("SELECT COUNT(*) AS total FROM dbo.Citizen") or {}
    staff_count = db.fetchone(
        """
        SELECT COUNT(*) AS total
        FROM dbo.Staff AS s
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        WHERE a.account_type = 'Staff' AND a.role_name = 'Staff'
          AND a.is_active = 1 AND d.is_active = 1
        """
    ) or {}

    dept_stats = db.fetchall(
        """
        SELECT dept_id, dept_name, category, complaint_count, resolved_count
        FROM dbo.vw_DepartmentComplaintReport
        ORDER BY complaint_count DESC
        """
    )

    staff_workload = db.fetchall(
        """
        SELECT staff_id, full_name, designation, active_cases, dept_name, is_active
        FROM dbo.vw_StaffWorkload AS w
        WHERE EXISTS
        (
            SELECT 1
            FROM dbo.Auth_Account AS a
            WHERE a.staff_id = w.staff_id
              AND a.account_type = 'Staff'
              AND a.role_name = 'Staff'
        )
        ORDER BY active_cases DESC
        """
    )

    fb = db.fetchone(
        """
        SELECT COUNT(*) AS total_reviews, AVG(CAST(rating AS FLOAT)) AS avg_rating
        FROM dbo.Feedback
        """
    ) or {}

    return {
        "metrics": {
            "totalComplaints": comp.get("total_complaints", 0) or 0,
            "pendingComplaints": pending.get("pending", 0) or 0,
            "inProgressComplaints": comp.get("in_progress", 0) or 0,
            "resolvedComplaints": comp.get("resolved", 0) or 0,
            "rejectedComplaints": comp.get("rejected", 0) or 0,
            "totalCitizens": citizens.get("total", 0) or 0,
            "totalStaff": staff_count.get("total", 0) or 0,
            "averageRating": round(float(fb["avg_rating"]), 2) if fb.get("avg_rating") else None,
            "totalReviews": fb.get("total_reviews", 0) or 0,
        },
        "departmentStats": dept_stats,
        "staffWorkload": staff_workload,
    }


def get_all_staff() -> list[dict]:
    return db.fetchall(
        """
        SELECT
            s.staff_id, s.full_name, s.designation, s.email, s.phone,
            s.active_cases, s.joined_at,
            d.dept_id, d.dept_name,
            a.role_name, a.is_active, a.password_reset_required
        FROM dbo.Staff AS s
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE a.account_type = 'Staff' AND a.role_name = 'Staff'
          AND d.is_active = 1
        ORDER BY s.full_name
        """
    )


def get_assignable_staff(dept_id: int, complaint_id: int) -> list[dict]:
    return db.fetchall(
        """
        SELECT
            s.staff_id, s.full_name, s.designation,
            workload.active_cases, d.dept_id, d.dept_name
        FROM dbo.Staff AS s
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        CROSS APPLY
        (
            SELECT
                COUNT(*) AS active_cases,
                COUNT(CASE WHEN c.complaint_id <> ? THEN 1 END) AS other_active_cases
            FROM dbo.Complaint AS c
            WHERE c.staff_id = s.staff_id
              AND c.status = 'In Progress'
        ) AS workload
        WHERE a.account_type = 'Staff'
          AND a.role_name = 'Staff'
          AND a.is_active = 1
          AND d.is_active = 1
          AND s.dept_id = ?
          AND workload.other_active_cases < 5
        ORDER BY s.full_name
        """,
        (complaint_id, dept_id),
    )


def get_staff_member(staff_id: int) -> dict | None:
    return db.fetchone(
        """
        SELECT
            s.staff_id, s.full_name, s.designation, s.email, s.phone,
            s.active_cases, s.joined_at,
            d.dept_id, d.dept_name,
            a.role_name, a.is_active
        FROM dbo.Staff AS s
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        LEFT JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE s.staff_id = ?
        """,
        (staff_id,),
    )


def get_staff_dashboard(staff_id: int) -> dict[str, Any]:
    staff = db.fetchone(
        """
        SELECT staff_id, full_name, designation, active_cases, dept_name,
               total_assigned, pending_count, resolved_count, rejected_count
        FROM dbo.vw_StaffWorkload
        WHERE staff_id = ?
        """,
        (staff_id,),
    )
    if not staff:
        raise ValueError("Staff member not found.")

    return {
        "staff": staff,
        "workload": {
            "activeCases": staff["active_cases"],
            "maxCapacity": 5,
            "utilizationPercentage": round((staff["active_cases"] / 5) * 100),
        },
        "counts": {
            "total": staff.get("total_assigned", 0) or 0,
            "pending": staff.get("pending_count", 0) or 0,
            "inProgress": staff.get("active_cases", 0) or 0,
            "resolved": staff.get("resolved_count", 0) or 0,
            "rejected": staff.get("rejected_count", 0) or 0,
        },
    }


def get_department_report(dept_id: int | None = None) -> list[dict]:
    return db.fetchall("EXEC dbo.sp_DeptReport ?", (dept_id,))


def create_staff_account(
    full_name: str,
    email: str,
    phone: str,
    designation: str,
    dept_id: int,
) -> dict:
    full_name = full_name.strip()
    email = email.strip().lower()
    phone = phone.strip()
    designation = designation.strip()
    if not full_name or len(full_name) > 50:
        raise ValueError("Full name must be between 1 and 50 characters.")
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address of 254 characters or fewer.")
    if not re.fullmatch(r"03\d{9}", phone):
        raise ValueError("Enter a valid Pakistani mobile number in 03XXXXXXXXX format.")
    if not designation or len(designation) > 50:
        raise ValueError("Designation must be between 1 and 50 characters.")
    with db.transaction() as cur:
        cur.execute(
            """
            SELECT dept_id
            FROM dbo.Department WITH (UPDLOCK, HOLDLOCK)
            WHERE dept_id = ? AND is_active = 1 AND category IN (?, ?, ?, ?, ?)
            """,
            (dept_id, *DEPARTMENT_CATEGORIES),
        )
        if cur.fetchone() is None:
            raise ValueError("Select one of the five active departments.")

        cur.execute(
            """
            SELECT COUNT(*)
            FROM dbo.Staff AS s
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
            INSERT INTO dbo.Staff (dept_id, full_name, designation, email, phone)
            OUTPUT INSERTED.staff_id INTO @NewStaff
            VALUES (?, ?, ?, ?, ?)
            SELECT staff_id FROM @NewStaff
            """,
            (dept_id, full_name, designation, email, phone),
        )
        staff_id = cur.fetchone()[0]
        temporary_password = _new_temporary_password(staff_id)
        pw_hash = hash_password(temporary_password)

        cur.execute(
            """
            INSERT INTO dbo.Auth_Account
                (account_type, staff_id, password_hash, role_name, is_active, password_reset_required)
            VALUES ('Staff', ?, ?, 'Staff', 1, 1)
            """,
            (staff_id, pw_hash),
        )

    _write_audit("INSERT", "Staff", staff_id, f"Staff account created: {email}")
    return {
        "staff_id": staff_id,
        "full_name": full_name,
        "email": email,
        "temporary_password": temporary_password,
    }


def _new_temporary_password(staff_id: int) -> str:
    return f"Staff-{staff_id}-{secrets.token_urlsafe(18)}"


def reset_all_staff_passwords() -> list[dict]:
    credentials = []
    with db.transaction() as cur:
        cur.execute(
            """
            SELECT a.account_id, s.staff_id, s.full_name, s.email, d.dept_name
            FROM dbo.Auth_Account AS a WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE a.account_type = 'Staff' AND a.role_name = 'Staff'
            ORDER BY s.staff_id
            """
        )
        accounts = cur.fetchall()
        for account_id, staff_id, full_name, email, dept_name in accounts:
            temporary_password = _new_temporary_password(staff_id)
            cur.execute(
                """
                UPDATE dbo.Auth_Account
                SET password_hash = ?, password_reset_required = 1
                WHERE account_id = ?
                """,
                (hash_password(temporary_password), account_id),
            )
            credentials.append(
                {
                    "staff_id": staff_id,
                    "full_name": full_name,
                    "email": email,
                    "dept_name": dept_name,
                    "temporary_password": temporary_password,
                }
            )

    for credential in credentials:
        _write_audit(
            "UPDATE",
            "Auth_Account",
            credential["staff_id"],
            "Staff password reset; change required at next login.",
        )
    return credentials


def set_staff_active_status(staff_id: int, is_active: bool) -> dict:
    with db.transaction() as cur:
        if is_active:
            cur.execute(
                """
                SELECT s.dept_id
                FROM dbo.Staff AS s
                INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
                WHERE s.staff_id = ?
                  AND a.account_type = 'Staff'
                  AND a.role_name = 'Staff'
                """,
                (staff_id,),
            )
            staff = cur.fetchone()
            if staff is None:
                raise ValueError("Staff account not found.")

            cur.execute(
                """
                SELECT dept_id
                FROM dbo.Department WITH (UPDLOCK, HOLDLOCK)
                WHERE dept_id = ? AND is_active = 1
                """,
                (staff[0],),
            )
            if cur.fetchone() is None:
                raise ValueError("Staff cannot be activated in an inactive department.")

            cur.execute(
                """
                SELECT COUNT(*)
                FROM dbo.Staff AS s
                INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
                WHERE s.dept_id = ?
                  AND a.account_type = 'Staff'
                  AND a.role_name = 'Staff'
                  AND a.is_active = 1
                  AND s.staff_id <> ?
                """,
                (staff[0], staff_id),
            )
            if cur.fetchone()[0] >= 2:
                raise ValueError("This department already has two active staff accounts.")

        cur.execute(
            """
            SET NOCOUNT ON;
            DECLARE @UpdatedStaff TABLE (staff_id INT NOT NULL);
            UPDATE dbo.Auth_Account
            SET is_active = ?
            OUTPUT INSERTED.staff_id INTO @UpdatedStaff
            WHERE staff_id = ? AND account_type = 'Staff' AND role_name = 'Staff'
            SELECT staff_id FROM @UpdatedStaff
            """,
            (1 if is_active else 0, staff_id),
        )
        if cur.fetchone() is None:
            raise ValueError("Staff account not found.")
    return {"staff_id": staff_id, "is_active": is_active}


def get_all_citizens() -> list[dict]:
    return db.fetchall(
        """
        SELECT
            c.citizen_id, c.full_name, c.email, c.phone, c.address, c.registered_at,
            COUNT(comp.complaint_id) AS complaint_count
        FROM dbo.Citizen AS c
        LEFT JOIN dbo.Complaint AS comp ON comp.citizen_id = c.citizen_id
        GROUP BY c.citizen_id, c.full_name, c.email, c.phone, c.address, c.registered_at
        ORDER BY c.registered_at DESC
        """
    )


def get_all_departments() -> list[dict]:
    departments = db.fetchall(
        """
        SELECT dept_id, dept_name, category, contact_email, contact_phone, head_officer
        FROM dbo.Department
        WHERE is_active = 1
          AND dept_name = category
          AND category IN (?, ?, ?, ?, ?)
        """,
        DEPARTMENT_CATEGORIES,
    )
    if (
        len(departments) != len(DEPARTMENT_CATEGORIES)
        or {department["category"] for department in departments} != set(DEPARTMENT_CATEGORIES)
    ):
        raise RuntimeError("The complete set of five approved departments is not deployed.")
    order = {name: index for index, name in enumerate(DEPARTMENT_CATEGORIES)}
    return sorted(departments, key=lambda department: order[department["category"]])


def create_department(
    dept_name: str,
    category: str,
    contact_email: str | None,
    contact_phone: str | None,
    head_officer: str | None,
) -> dict:
    dept_name = dept_name.strip()
    category = category.strip()
    contact_email = contact_email.strip().lower() if contact_email else None
    contact_phone = contact_phone.strip() if contact_phone else None
    head_officer = head_officer.strip() if head_officer else None
    if not dept_name or len(dept_name) > 50 or not category or len(category) > 50:
        raise ValueError("Department name and category must be between 1 and 50 characters.")
    if category not in DEPARTMENT_CATEGORIES or dept_name != category:
        raise ValueError("Only the five approved department names and categories are allowed.")
    if contact_email and (
        len(contact_email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email)
    ):
        raise ValueError("Enter a valid contact email address of 254 characters or fewer.")
    if contact_phone and not re.fullmatch(r"03\d{9}", contact_phone):
        raise ValueError("Enter a valid Pakistani mobile number in 03XXXXXXXXX format.")
    if head_officer and len(head_officer) > 50:
        raise ValueError("Head officer name must not exceed 50 characters.")

    with db.transaction() as cur:
        cur.execute(
            "SELECT dept_id FROM dbo.Department WITH (UPDLOCK, HOLDLOCK) WHERE is_active = 1"
        )
        active_departments = cur.fetchall()
        if len(active_departments) >= len(DEPARTMENT_CATEGORIES):
            raise ValueError("The five approved departments are already configured.")

        cur.execute(
            """
            INSERT INTO dbo.Department
                (dept_name, category, is_active, contact_email, contact_phone, head_officer)
            OUTPUT INSERTED.dept_id
            VALUES (?, ?, 1, ?, ?, ?)
            """,
            (dept_name, category, contact_email, contact_phone, head_officer),
        )
        dept_id = cur.fetchone()[0]
    return {"dept_id": dept_id, "dept_name": dept_name}


def get_all_feedback() -> list[dict]:
    return db.fetchall(
        """
        SELECT
            f.feedback_id, f.rating, f.comments, f.submitted_at,
            c.complaint_id, c.title AS complaint_title,
            cit.full_name AS citizen_name
        FROM dbo.Feedback AS f
        INNER JOIN dbo.Complaint AS c ON c.complaint_id = f.complaint_id
        INNER JOIN dbo.Citizen AS cit ON cit.citizen_id = f.citizen_id
        ORDER BY f.submitted_at DESC
        """
    )


def get_audit_logs(limit: int = 200) -> list[dict]:
    limit = max(1, min(limit, 1000))
    return db.fetchall(
        f"""
        SELECT TOP {limit}
            log_id,
            operation_type,
            table_name,
            record_id,
            action_details AS error_message,
            action_by,
            logged_at
        FROM dbo.Audit_Log
        ORDER BY logged_at DESC
        """
    )

