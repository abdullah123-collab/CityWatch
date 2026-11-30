from io import BytesIO
from unittest.mock import Mock

from fastapi import UploadFile
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.routers.citizen import _save_upload


client = TestClient(app, follow_redirects=False)


def test_uploads_are_not_mounted_as_public_static_content():
    assert client.get("/uploads/does-not-exist").status_code == 404


def test_upload_signature_and_type_are_validated(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    upload = UploadFile(
        filename="evidence.png",
        file=BytesIO(b"not a png"),
        headers={"content-type": "image/png"},
    )

    try:
        _save_upload(upload, "new")
    except ValueError as exc:
        assert "valid PDF, JPEG, PNG, or WEBP" in str(exc)
    else:
        raise AssertionError("Invalid upload content was accepted")


def test_valid_upload_is_staged_with_server_selected_mime(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    upload = UploadFile(
        filename="evidence.png",
        file=BytesIO(b"\x89PNG\r\n\x1a\nvalid"),
        headers={"content-type": "text/plain"},
    )

    metadata = _save_upload(upload, "new")

    assert metadata["mime_type"] == "image/png"
    assert metadata["file_path"].startswith(str(tmp_path))
