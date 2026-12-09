"""Opt-in backfill of legacy attachment files into SQL Server."""
from __future__ import annotations

import argparse
from pathlib import Path

from app.core import database as db
from app.core.config import settings


def _read_legacy_file(file_path: str, expected_size: int) -> bytes:
    upload_root = settings.upload_path.resolve(strict=True)
    path = Path(file_path).resolve(strict=True)
    try:
        path.relative_to(upload_root)
    except ValueError as exc:
        raise ValueError("Attachment path is outside the configured upload directory.") from exc

    if not path.is_file():
        raise ValueError("Attachment path does not refer to a regular file.")

    contents = path.read_bytes()
    max_size = min(settings.max_upload_size_bytes, 5 * 1024 * 1024)
    if not 1 <= len(contents) <= max_size:
        raise ValueError("Attachment size is outside the configured limit of 1 byte to 5 MB.")
    if len(contents) != expected_size:
        raise ValueError("Attachment file size does not match the SQL metadata.")
    return contents


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill legacy disk attachments; dry-run unless --apply is supplied."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write attachment bytes to SQL Server; legacy files and paths are retained",
    )
    args = parser.parse_args()

    with db.get_cursor() as cursor:
        cursor.execute(
            """
            SELECT name, is_nullable
            FROM sys.columns
            WHERE object_id = OBJECT_ID(N'dbo.Complaint_Attachment')
            """
        )
        columns = {row[0].lower(): bool(row[1]) for row in cursor.fetchall()}
        if (
            "attachment_id" not in columns
            or "file_path" not in columns
            or "file_size" not in columns
            or "file_data" not in columns
            or not columns["file_data"]
        ):
            print(
                "This database does not have the legacy nullable file_path/file_data "
                "attachment schema; no rows were changed."
            )
            return

        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if args.apply else ""
        cursor.execute(
            f"""
            SELECT attachment_id, file_path, file_size
            FROM dbo.Complaint_Attachment{lock_hint}
            WHERE file_data IS NULL AND file_path IS NOT NULL
            ORDER BY attachment_id
            """
        )
        attachments = cursor.fetchall()
        if not attachments:
            print("No legacy path-based attachments require backfill.")
            return

        updated = 0
        for attachment_id, file_path, file_size in attachments:
            contents = _read_legacy_file(file_path, file_size)
            if args.apply:
                cursor.execute(
                    """
                    UPDATE dbo.Complaint_Attachment
                    SET file_data = ?
                    WHERE attachment_id = ? AND file_data IS NULL
                    """,
                    (contents, attachment_id),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError(
                        f"Attachment #{attachment_id} changed during backfill; transaction aborted."
                    )
                updated += 1

    if args.apply:
        print(f"Backfilled {updated} attachment(s). Legacy files and paths were retained.")
    else:
        print(
            f"Validated {len(attachments)} attachment(s); no database rows were changed. "
            "Review the results and rerun with --apply to write bytes."
        )


if __name__ == "__main__":
    main()
