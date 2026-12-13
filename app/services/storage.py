from __future__ import annotations

import hashlib
import re
import uuid

from flask import current_app

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.services.db import rows

ALLOWED_IMAGE_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}


def detect_image_type(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in {b"GIF87a", b"GIF89a"}:
        return "image/gif"
    return None


def upload_image(file_storage):
    if file_storage is None:
        raise HttpError(400, "Choose an image to upload.")
    if not file_storage.mimetype or not file_storage.mimetype.startswith("image/"):
        raise HttpError(400, "Please upload a PNG, JPEG, WebP or GIF image.")

    max_bytes = current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024
    data = file_storage.stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HttpError(
            413,
            f"Image is too large. The limit is {current_app.config['MAX_UPLOAD_MB']} MB.",
        )
    mime = detect_image_type(data)
    if not mime or mime not in ALLOWED_IMAGE_TYPES:
        raise HttpError(
            400,
            "That file is not a supported image. Upload a PNG, JPEG, WebP or GIF.",
        )

    original = str(file_storage.filename or "image")
    base = re.sub(r"\.[a-z0-9]+$", "", original, flags=re.IGNORECASE)
    base = re.sub(r"[^a-zA-Z0-9_-]+", "-", base).strip("-")[:60] or "image"
    filename = f"{base}.{ALLOWED_IMAGE_TYPES[mime]}"
    storage_path = f"images/{uuid.uuid4().hex}/{filename}"
    checksum = hashlib.sha256(data).hexdigest()
    client = get_database_client()
    bucket = client.storage.from_(current_app.config["STORAGE_BUCKET"])
    bucket.upload(
        storage_path,
        data,
        file_options={"content-type": mime, "upsert": "false"},
    )
    try:
        inserted = rows(
            client.table("images")
            .insert(
                {
                    "filename": filename,
                    "mime_type": mime,
                    "byte_size": len(data),
                    "checksum": checksum,
                    "storage_path": storage_path,
                }
            )
            .select("id,mime_type,byte_size,filename")
            .execute()
        )
    except Exception:
        bucket.remove([storage_path])
        raise
    return inserted[0]
