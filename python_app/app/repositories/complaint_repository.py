"""Complaint repository for CityWatch, using Database/01_Database_Schema.sql."""
from __future__ import annotations

import logging
from typing import Any

from app.core import database as db
from app.core.departments import DEPARTMENT_CATEGORIES

logger = logging.getLogger(__name__)

VALID_STATUSES = ("Pending", "In Progress", "Resolved", "Rejected")
ALLOWED_TRANSITIONS = {
    "Pending": ["In Progress", "Rejected"],
    "In Progress": ["Resolved", "Rejected"],
    "Resolved": [],
    "Rejected": [],
}
VALID_PRIORITIES = ("Low", "Medium", "High", "Critical")
VALID_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}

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
        logger.warning("Audit write failed: %s", exc)




# ── Citizen complaint queries ──────────────────────────────────────────────────

def get_complaints_for_citizen(
    citizen_id: int,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    sort: str = "newest",
) -> list[dict[str, Any]]:
    direction = "ASC" if sort == "oldest" else "DESC"
    rows = db.fetchall(
        f"""
        SELECT
            c.complaint_id, c.title, c.description, c.category, c.priority,
            c.status, c.submitted_at, c.resolved_at,
            d.dept_name AS department,
            s.full_name AS assigned_staff,
            l.area_name, l.city, l.district, l.pincode,
            (SELECT COUNT(*) FROM dbo.Complaint_Attachment WHERE complaint_id = c.complaint_id)
                AS attachment_count
        FROM dbo.Complaint AS c
        INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
        INNER JOIN dbo.Location AS l ON l.location_id = c.location_id
        LEFT JOIN dbo.Staff AS s ON s.staff_id = c.staff_id
        WHERE c.citizen_id = ?
          AND (? IS NULL OR c.title LIKE ? OR c.description LIKE ?)
          AND (? IS NULL OR c.status = ?)
          AND (? IS NULL OR c.priority = ?)
        ORDER BY c.submitted_at {direction}
        """,
        (
            citizen_id,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            status if status and status != "All" else None,
            status if status and status != "All" else None,
            priority if priority and priority != "All" else None,
            priority if priority and priority != "All" else None,
        ),
    )
    return rows


def get_complaint_access(complaint_id: int) -> dict[str, Any] | None:
    """Return only the ownership and assignment fields needed for access checks."""
    return db.fetchone(
        """
        SELECT complaint_id, citizen_id, staff_id, dept_id, category
        FROM dbo.Complaint
        WHERE complaint_id = ?
        """,
        (complaint_id,),
    )


def get_complaint_details(complaint_id: int, user: dict) -> dict[str, Any]:
    """
    Fetch full complaint data including location, history, attachments, and feedback.
    Enforces ownership: citizens may only see their own complaints.
    Staff may only see complaints in their own department; admins see all.
    """
    row = db.fetchone(
        """
        SELECT
            c.complaint_id, c.title, c.description, c.category, c.priority,
            c.status, c.submitted_at, c.resolved_at,
            cit.citizen_id, cit.full_name AS citizen_name,
            cit.email AS citizen_email, cit.phone AS citizen_phone,
            d.dept_id, d.dept_name AS department,
            s.staff_id, s.full_name AS assigned_staff,
            l.area_name, l.city, l.district, l.pincode,
            loc.location_id
        FROM dbo.Complaint AS c
        INNER JOIN dbo.Citizen AS cit ON cit.citizen_id = c.citizen_id
        INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
        INNER JOIN dbo.Location AS l ON l.location_id = c.location_id
        LEFT JOIN dbo.Staff AS s ON s.staff_id = c.staff_id
        INNER JOIN dbo.Location AS loc ON loc.location_id = c.location_id
        WHERE c.complaint_id = ?
        """,
        (complaint_id,),
    )
    if not row:
        raise ValueError(f"Complaint #{complaint_id} not found.")

    role = user.get("role_name")
    if role == "Citizen" and row["citizen_id"] != user.get("citizen_id"):
        raise PermissionError("You do not have permission to view this complaint.")
    if role == "Staff" and row.get("dept_id") != user.get("dept_id"):
        raise PermissionError("This complaint is outside your department.")

    # History
    history = db.fetchall(
        """
        SELECT h.history_id, h.old_status, h.new_status, h.remarks, h.changed_at,
               s.full_name AS staff_name, s.designation AS staff_designation
        FROM dbo.Complaint_History AS h
        LEFT JOIN dbo.Staff AS s ON s.staff_id = h.staff_id
        WHERE h.complaint_id = ?
        ORDER BY h.changed_at ASC
        """,
        (complaint_id,),
    )

    # Attachments
    attachments = db.fetchall(
        """
        SELECT attachment_id, file_name, mime_type, file_size, uploaded_at
        FROM dbo.Complaint_Attachment
        WHERE complaint_id = ?
        ORDER BY uploaded_at ASC
        """,
        (complaint_id,),
    )

    # Feedback
    feedback = db.fetchall(
        """
        SELECT feedback_id, rating, comments, submitted_at
        FROM dbo.Feedback
        WHERE complaint_id = ?
        ORDER BY submitted_at DESC
        """,
        (complaint_id,),
    )

    # For staff: only show citizen phone if this complaint is assigned to them
    complaint = dict(row)
    if role == "Citizen":
        complaint.pop("citizen_phone", None)

    return {
        "complaint": complaint,
        "history": history,
        "attachments": attachments,
        "feedback": feedback,
    }


def create_complaint(
    citizen_id: int,
    dept_id: int,
    title: str,
    description: str,
    category: str,
    priority: str,
    location: dict,
    attachments: list[dict] | None = None,
) -> dict[str, Any]:
    """
    Create a complaint with Location, Complaint, optional attachments, and
    initial Complaint_History row – all in one transaction.
    Mirrors Express complaintService.createComplaint.
    """
    # Validate priority
    if priority not in VALID_PRIORITIES:
        raise ValueError(f"Priority must be one of: {', '.join(VALID_PRIORITIES)}.")
    if not title.strip() or len(title) > 50:
        raise ValueError("Complaint title must be between 1 and 50 characters.")
    if not description.strip():
        raise ValueError("Complaint description is required.")
    if attachments and len(attachments) > 5:
        raise ValueError("No more than five attachments may be submitted.")
    for attachment in attachments or []:
        file_data = attachment.get("file_data")
        if (
            not attachment.get("file_name")
            or len(attachment["file_name"]) > 50
            or not isinstance(file_data, bytes)
            or not 1 <= len(file_data) <= 5 * 1024 * 1024
            or attachment.get("file_size") != len(file_data)
            or attachment.get("mime_type") not in VALID_ATTACHMENT_TYPES
        ):
            raise ValueError("Attachment metadata or content is invalid.")

    # Check duplicate (within 30 seconds)
    dup = db.fetchone(
        """
        SELECT TOP 1 complaint_id
        FROM dbo.Complaint
        WHERE citizen_id = ? AND title = ?
          AND submitted_at > DATEADD(SECOND, -30, SYSDATETIME())
        """,
        (citizen_id, title),
    )
    if dup:
        raise ValueError(
            f"An identical complaint was already submitted (#{dup['complaint_id']}). "
            "Please avoid submitting the same report twice."
        )

    with db.transaction() as cur:
        cur.execute(
            """
            SELECT category
            FROM dbo.Department
            WHERE dept_id = ? AND is_active = 1
            """,
            (dept_id,),
        )
        department = cur.fetchone()
        if department is None:
            raise ValueError("Select one of the five active departments.")
        category = department[0]
        if category not in DEPARTMENT_CATEGORIES:
            raise ValueError("The selected department has an invalid complaint category.")

        # 1. Insert Location
        cur.execute(
            """
            INSERT INTO dbo.Location (area_name, city, district, pincode)
            OUTPUT INSERTED.location_id
            VALUES (?, ?, ?, ?)
            """,
            (
                (location.get("areaName") or location.get("area_name") or "").strip(),
                (location.get("city") or "").strip(),
                (location.get("district") or "").strip(),
                (location.get("pincode") or "")[:10],
            ),
        )
        location_id = cur.fetchone()[0]

        # 2. Insert Complaint
        cur.execute(
            """
            INSERT INTO dbo.Complaint
              (citizen_id, dept_id, location_id, title, description, category, priority, status)
            OUTPUT INSERTED.complaint_id
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (citizen_id, dept_id, location_id, title, description, category, priority),
        )
        complaint_id = cur.fetchone()[0]

        # 3. Initial history entry
        cur.execute(
            """
            INSERT INTO dbo.Complaint_History
              (complaint_id, staff_id, old_status, new_status, remarks)
            VALUES (?, NULL, 'New', 'Pending', 'Complaint submitted by citizen.')
            """,
            (complaint_id,),
        )

        # 4. Attachments (if any)
        if attachments:
            for attachment in attachments:
                cur.execute(
                    """
                    INSERT INTO dbo.Complaint_Attachment
                      (complaint_id, file_name, file_data, mime_type, file_size)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        complaint_id,
                        attachment["file_name"],
                        attachment["file_data"],
                        attachment["mime_type"],
                        attachment["file_size"],
                    ),
                )


    _write_audit("INSERT", "Complaint", complaint_id,
                 f"Citizen #{citizen_id} submitted complaint #{complaint_id}")

    return {"complaint_id": complaint_id}


def add_feedback(complaint_id: int, citizen_id: int, rating: int, comments: str | None) -> dict:
    """Add citizen feedback for a resolved complaint."""
    if not (1 <= rating <= 5):
        raise ValueError("Rating must be between 1 and 5.")
    if comments is not None and len(comments) > 1000:
        raise ValueError("Feedback comments must be 1000 characters or fewer.")

    with db.transaction() as cur:
        cur.execute(
            """
            INSERT INTO dbo.Feedback (complaint_id, citizen_id, rating, comments)
            OUTPUT INSERTED.feedback_id
            SELECT complaint_id, citizen_id, ?, ?
            FROM dbo.Complaint WITH (UPDLOCK, HOLDLOCK)
            WHERE complaint_id = ? AND citizen_id = ? AND status = 'Resolved'
            """,
            (rating, comments, complaint_id, citizen_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError("Feedback is only allowed on your own resolved complaint.")
        feedback_id = row[0]

    return {"feedback_id": feedback_id, "rating": rating}


def get_attachment_meta(complaint_id: int, attachment_id: int, user: dict) -> dict | None:
    role = user.get("role_name")
    citizen_id = user.get("citizen_id") if role == "Citizen" else None
    staff_id = user.get("staff_id") if role in {"Staff", "Admin"} else None
    account_id = user.get("account_id") if role == "Admin" else None
    dept_id = user.get("dept_id") if role == "Staff" else None
    return db.fetchone(
        """
        SELECT a.attachment_id, a.file_name, a.file_data, a.mime_type, a.file_size
        FROM dbo.Complaint_Attachment AS a
        INNER JOIN dbo.Complaint AS c ON c.complaint_id = a.complaint_id
        WHERE a.complaint_id = ? AND a.attachment_id = ?
          AND (
              (
                  ? = 'Admin'
                  AND EXISTS (
                      SELECT 1
                      FROM dbo.Auth_Account AS admin_account
                      WHERE admin_account.account_id = ?
                        AND admin_account.staff_id = ?
                        AND admin_account.account_type = 'Staff'
                        AND admin_account.role_name = 'Admin'
                        AND admin_account.is_active = 1
                  )
              )
              OR (? = 'Citizen' AND c.citizen_id = ?)
              OR (
                  ? = 'Staff'
                  AND c.dept_id = ?
                  AND EXISTS (
                      SELECT 1
                      FROM dbo.Staff AS viewer
                      INNER JOIN dbo.Auth_Account AS account
                          ON account.staff_id = viewer.staff_id
                         AND account.account_type = 'Staff'
                         AND account.role_name = 'Staff'
                         AND account.is_active = 1
                      WHERE viewer.staff_id = ?
                        AND viewer.dept_id = c.dept_id
                  )
              )
          )
        """,
        (
            complaint_id,
            attachment_id,
            role,
            account_id,
            staff_id,
            role,
            citizen_id,
            role,
            dept_id,
            staff_id,
        ),
    )


# ── Staff complaint queries ────────────────────────────────────────────────────

def get_assigned_complaints(
    staff_id: int,
    dept_id: int,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
) -> list[dict]:
    return db.fetchall(
        """
        SELECT
            c.complaint_id, c.title, c.description, c.category, c.priority,
            c.status, c.submitted_at, c.resolved_at,
            d.dept_name AS department,
            cit.full_name AS citizen_name, cit.email AS citizen_email, cit.phone AS citizen_phone,
            l.area_name, l.city, l.district, l.pincode,
            (SELECT COUNT(*) FROM dbo.Complaint_Attachment WHERE complaint_id = c.complaint_id)
                AS attachment_count
        FROM dbo.Complaint AS c
        INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
        INNER JOIN dbo.Citizen AS cit ON cit.citizen_id = c.citizen_id
        INNER JOIN dbo.Location AS l ON l.location_id = c.location_id
        WHERE c.staff_id = ?
          AND c.dept_id = ?
          AND EXISTS (
              SELECT 1
              FROM dbo.Staff AS viewer
              WHERE viewer.staff_id = ?
                AND viewer.dept_id = c.dept_id
          )
          AND (? IS NULL OR c.title LIKE ? OR c.description LIKE ? OR cit.full_name LIKE ?)
          AND (? IS NULL OR c.status = ?)
          AND (? IS NULL OR c.priority = ?)
        ORDER BY c.submitted_at DESC
        """,
        (
            staff_id,
            dept_id,
            staff_id,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            status if status and status != "All" else None,
            status if status and status != "All" else None,
            priority if priority and priority != "All" else None,
            priority if priority and priority != "All" else None,
        ),
    )


def update_complaint_status(
    staff_id: int | None,
    complaint_id: int,
    new_status: str,
    remarks: str,
    actor_name: str | None = None,
) -> dict:
    """
    Update complaint status through the SQL procedure; the database trigger
    records the status history and audit event. FastAPI must authorize the
    caller; a missing staff_id is reserved for an authorized administrator.
    """
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{new_status}'. Allowed: {', '.join(VALID_STATUSES)}.")

    trimmed_remarks = remarks.strip()
    if not trimmed_remarks:
        raise ValueError("Remarks are required when updating a complaint status.")
    if len(trimmed_remarks) > 2000:
        raise ValueError("Remarks must be 2000 characters or fewer.")

    with db.transaction() as cur:
        cur.execute(
            "EXEC dbo.sp_UpdateComplaintStatus ?, ?, ?, ?, ?",
            (
                complaint_id,
                staff_id,
                new_status,
                trimmed_remarks,
                actor_name,
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise RuntimeError("Status procedure returned no result.")

    return {
        "complaint_id": row[0],
        "old_status": row[1],
        "new_status": row[2],
        "reopened": bool(row[3]),
    }


# ── Admin complaint queries ────────────────────────────────────────────────────

def get_all_complaints(
    search: str | None = None,
    department_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    sort: str = "newest",
) -> list[dict]:
    direction = "ASC" if sort == "oldest" else "DESC"
    return db.fetchall(
        f"""
        SELECT
            complaint_id, title, description, category, priority, status,
            submitted_at, resolved_at, dept_id, department, staff_id,
            assigned_staff, citizen_id, citizen_name, citizen_email,
            area_name, city, district, pincode
        FROM dbo.vw_ComplaintDetails
        WHERE (? IS NULL OR title LIKE ? OR description LIKE ? OR citizen_name LIKE ?)
          AND (? IS NULL OR dept_id = ?)
          AND (? IS NULL OR status = ?)
          AND (? IS NULL OR priority = ?)
        ORDER BY submitted_at {direction}
        """,
        (
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            f"%{search}%" if search else None,
            department_id, department_id,
            status if status and status != "All" else None,
            status if status and status != "All" else None,
            priority if priority and priority != "All" else None,
            priority if priority and priority != "All" else None,
        ),
    )


def assign_complaint(complaint_id: int, staff_id: int, admin_name: str) -> dict:
    """Assign a complaint through SQL; status history/audit are trigger-owned."""
    with db.transaction() as cur:
        cur.execute(
            "EXEC dbo.sp_AssignComplaint ?, ?, ?",
            (complaint_id, staff_id, admin_name),
        )
        row = cur.fetchone()
        if row is None:
            raise RuntimeError("Assignment procedure returned no result.")

    return {"staff_id": row[0], "staff_name": row[1]}
