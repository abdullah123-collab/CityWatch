"""MongoDB persistence for flexible complaint-specific details."""
from __future__ import annotations

import json
import math
import threading
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, MongoClient
from pymongo.errors import CollectionInvalid, DuplicateKeyError, PyMongoError

from app.core.config import settings

COLLECTION_NAME = "complaint_extra_details"

_client: MongoClient | None = None
_client_lock = threading.Lock()
_collection_initialized = False
_collection_lock = threading.Lock()

_COLLECTION_VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["complaint_id", "category", "details", "created_by", "created_at", "updated_at"],
        "properties": {
            "complaint_id": {"bsonType": "int", "minimum": 1},
            "category": {"bsonType": "string", "minLength": 1, "maxLength": 50},
            "details": {"bsonType": "object"},
            "created_by": {
                "bsonType": "object",
                "required": ["role", "user_id"],
                "properties": {
                    "role": {"enum": ["Citizen", "Staff", "Admin"]},
                    "user_id": {"bsonType": ["int", "string"]},
                },
            },
            "created_at": {"bsonType": "date"},
            "updated_at": {"bsonType": "date"},
        },
    }
}


class MongoDBNotConfigured(RuntimeError):
    """Raised when MongoDB is disabled or lacks a connection URI."""


class DuplicateComplaintDetails(ValueError):
    """Raised when a complaint already has a details document."""


def validate_details(category: str, details: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    category = category.strip() if isinstance(category, str) else ""
    if not category or len(category) > 50:
        raise ValueError("Category must be between 1 and 50 characters.")
    if not isinstance(details, dict) or not details:
        raise ValueError("Details must be a non-empty JSON object.")

    def validate_value(value: Any, depth: int = 0) -> None:
        if depth > 5:
            raise ValueError("Complaint details may not be nested more than five levels.")
        if value is None or isinstance(value, (bool, int, str)):
            if isinstance(value, str) and len(value) > 2000:
                raise ValueError("Complaint detail values must not exceed 2000 characters.")
            if isinstance(value, int) and not isinstance(value, bool):
                if value < -(2 ** 63) or value > (2 ** 63) - 1:
                    raise ValueError("Complaint detail integers must fit in a signed 64-bit value.")
            return
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("Complaint details must contain finite numbers.")
            return
        if isinstance(value, list):
            if len(value) > 100:
                raise ValueError("Complaint detail lists may contain at most 100 values.")
            for item in value:
                validate_value(item, depth + 1)
            return
        if isinstance(value, dict):
            for key, nested_value in value.items():
                if (
                    not isinstance(key, str)
                    or not key.strip()
                    or len(key) > 64
                    or "." in key
                    or key.startswith("$")
                ):
                    raise ValueError("Complaint detail keys are invalid.")
                validate_value(nested_value, depth + 1)
            return
        raise ValueError("Complaint details must contain JSON-compatible values only.")

    validate_value(details)
    encoded = json.dumps(details, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > 16 * 1024:
        raise ValueError("Complaint details must not exceed 16 KB.")
    return category, details


def _get_collection():
    global _client, _collection_initialized
    if not settings.mongo_enabled:
        raise MongoDBNotConfigured("MongoDB integration is disabled.")
    if not settings.mongo_uri.strip():
        raise MongoDBNotConfigured("MongoDB URI is not configured.")
    if not settings.mongo_database.strip():
        raise MongoDBNotConfigured("MongoDB database name is not configured.")

    if _client is None:
        with _client_lock:
            if _client is None:
                _client = MongoClient(
                    settings.mongo_uri,
                    serverSelectionTimeoutMS=settings.mongo_server_selection_timeout_ms,
                    appname="CityWatch",
                )

    database = _client[settings.mongo_database]
    collection = database[COLLECTION_NAME]
    if not _collection_initialized:
        with _collection_lock:
            if not _collection_initialized:
                existing = database.list_collection_names(
                    filter={"name": COLLECTION_NAME}
                )
                if not existing:
                    try:
                        database.create_collection(
                            COLLECTION_NAME,
                            validator=_COLLECTION_VALIDATOR,
                            validationLevel="strict",
                        )
                    except CollectionInvalid:
                        if not database.list_collection_names(
                            filter={"name": COLLECTION_NAME}
                        ):
                            raise
                else:
                    database.command(
                        "collMod",
                        COLLECTION_NAME,
                        validator=_COLLECTION_VALIDATOR,
                        validationLevel="strict",
                    )
                collection.create_index(
                    [("complaint_id", ASCENDING)],
                    unique=True,
                    name="uq_complaint_extra_details_complaint_id",
                )
                collection.create_index(
                    [("created_by.user_id", ASCENDING), ("updated_at", -1)],
                    name="ix_complaint_extra_details_creator_updated",
                )
                _collection_initialized = True
    return collection


def _serialize(document: dict[str, Any] | None) -> dict[str, Any] | None:
    if document is None:
        return None
    document.pop("_id", None)
    for key in ("created_at", "updated_at"):
        value = document.get(key)
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            document[key] = value.astimezone(timezone.utc).isoformat()
    return document


def get_details(complaint_id: int) -> dict[str, Any] | None:
    return _serialize(_get_collection().find_one({"complaint_id": complaint_id}))


def create_details(
    complaint_id: int,
    category: str,
    details: dict[str, Any],
    created_by: dict[str, Any],
) -> dict[str, Any]:
    category, details = validate_details(category, details)
    now = datetime.now(timezone.utc)
    document = {
        "complaint_id": complaint_id,
        "category": category,
        "details": details,
        "created_by": created_by,
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = _get_collection().insert_one(document)
    except DuplicateKeyError as exc:
        raise DuplicateComplaintDetails(
            "Additional details already exist for this complaint."
        ) from exc
    document["_id"] = result.inserted_id
    return _serialize(document)


def update_details(
    complaint_id: int,
    category: str,
    details: dict[str, Any],
) -> dict[str, Any] | None:
    category, details = validate_details(category, details)
    document = _get_collection().find_one_and_update(
        {"complaint_id": complaint_id},
        {"$set": {
            "category": category,
            "details": details,
            "updated_at": datetime.now(timezone.utc),
        }},
        return_document=True,
    )
    return _serialize(document)


def delete_details(complaint_id: int) -> bool:
    result = _get_collection().delete_one({"complaint_id": complaint_id})
    return result.deleted_count == 1
