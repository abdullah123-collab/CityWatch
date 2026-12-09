"""Authenticated API for flexible MongoDB complaint details."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import PyMongoError

from app.core import database as sql_db
from app.core.security import get_current_user
from app.repositories import complaint_repository as complaint_repo
from app.repositories import mongo_repository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/complaints", tags=["complaint-details"])


class ComplaintDetailsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=50)
    details: dict[str, Any]


def _authorize(
    request: Request,
    complaint_id: int,
    *,
    write: bool = False,
) -> tuple[dict, dict]:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        complaint = complaint_repo.get_complaint_access(complaint_id)
    except sql_db.DatabaseNotEnabled:
        raise HTTPException(status_code=503, detail="SQL Server access is unavailable.")
    except Exception as exc:
        logger.error(
            "Could not verify complaint access (%s).",
            type(exc).__name__,
        )
        raise HTTPException(status_code=503, detail="Complaint access could not be verified.")
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    role = user.get("role_name")
    if role == "Citizen":
        allowed = complaint["citizen_id"] == user.get("citizen_id")
    elif role in {"Staff", "Admin"}:
        if user.get("account_source") == "sql_server":
            from app.repositories import auth_repository
            try:
                account_state = auth_repository.get_staff_account_state(
                    user["account_id"], user["staff_id"]
                )
            except Exception as exc:
                logger.error("Could not verify complaint API account (%s).", type(exc).__name__)
                raise HTTPException(
                    status_code=503,
                    detail="Account access could not be verified.",
                ) from exc
            if (
                not account_state
                or not account_state["is_active"]
                or account_state["role_name"] != role
            ):
                raise HTTPException(status_code=403, detail="Account access is no longer active.")
            if role == "Staff":
                user["dept_id"] = account_state["dept_id"]
        allowed = (
            complaint.get("dept_id") == user.get("dept_id")
            if role == "Staff"
            else True
        )
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="You may not access this complaint.")
    if write and role not in {"Citizen", "Admin"}:
        raise HTTPException(status_code=403, detail="Only the complaint owner or an administrator may change details.")
    return user, complaint


def _run_mongo(operation):
    try:
        return operation()
    except mongo_repository.MongoDBNotConfigured:
        raise HTTPException(status_code=503, detail="MongoDB integration is not configured.")
    except PyMongoError as exc:
        logger.error(
            "Complaint details storage is unavailable (%s).",
            type(exc).__name__,
        )
        raise HTTPException(status_code=503, detail="Complaint details storage is unavailable.")


@router.get("/{complaint_id}/details")
def read_complaint_details(
    request: Request,
    complaint_id: int = Path(gt=0),
):
    _authorize(request, complaint_id)
    document = _run_mongo(lambda: mongo_repository.get_details(complaint_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Additional complaint details not found.")
    return document


@router.post("/{complaint_id}/details", status_code=201)
def create_complaint_details(
    payload: ComplaintDetailsPayload,
    request: Request,
    complaint_id: int = Path(gt=0),
):
    user, complaint = _authorize(request, complaint_id, write=True)
    if payload.category.strip().casefold() != complaint["category"].strip().casefold():
        raise HTTPException(status_code=422, detail="Category must match the complaint.")
    created_by = {
        "role": user["role_name"],
        "user_id": user.get("citizen_id") or user.get("staff_id") or user.get("account_id"),
    }
    try:
        return _run_mongo(lambda: mongo_repository.create_details(
            complaint_id, payload.category, payload.details, created_by
        ))
    except mongo_repository.DuplicateComplaintDetails as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.put("/{complaint_id}/details")
def update_complaint_details(
    payload: ComplaintDetailsPayload,
    request: Request,
    complaint_id: int = Path(gt=0),
):
    _, complaint = _authorize(request, complaint_id, write=True)
    if payload.category.strip().casefold() != complaint["category"].strip().casefold():
        raise HTTPException(status_code=422, detail="Category must match the complaint.")
    try:
        document = _run_mongo(lambda: mongo_repository.update_details(
            complaint_id, payload.category, payload.details
        ))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if document is None:
        raise HTTPException(status_code=404, detail="Additional complaint details not found.")
    return document


@router.delete("/{complaint_id}/details", status_code=204)
def delete_complaint_details(
    request: Request,
    complaint_id: int = Path(gt=0),
):
    _authorize(request, complaint_id, write=True)
    deleted = _run_mongo(lambda: mongo_repository.delete_details(complaint_id))
    if not deleted:
        raise HTTPException(status_code=404, detail="Additional complaint details not found.")
    return Response(status_code=204)
