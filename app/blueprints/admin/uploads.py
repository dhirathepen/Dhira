from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id
from app.security import consume_upload_attempt
from app.services.db import one_row, rows
from app.services.storage import upload_image

uploads = Blueprint("admin_uploads", __name__)


@uploads.post("")
def create_upload():
    if not consume_upload_attempt():
        raise HttpError(429, "Too many uploads. Please try again shortly.")
    if len(request.files) > 1 or len(request.form) > 10:
        raise HttpError(400, "The upload could not be processed.")
    image = request.files.get("image")
    saved = upload_image(image)
    return jsonify(
        {
            "image": {
                "id": saved["id"],
                "url": f"/api/images/{saved['id']}",
                "mime_type": saved["mime_type"],
                "byte_size": saved["byte_size"],
                "filename": saved["filename"],
            }
        }
    ), 201


@uploads.delete("/<image_id>")
def delete_upload(image_id: str):
    number = path_id(image_id, "Image not found.")
    image = one_row("images", {"id": number})
    if not image:
        raise HttpError(404, "Image not found.")
    client = get_database_client()
    references = (
        ("posts", "cover_image_id"),
        ("books", "cover_image_id"),
        ("author_profile", "profile_image_id"),
    )
    for table, field in references:
        if rows(client.table(table).select("id").eq(field, number).limit(1).execute()):
            raise HttpError(409, "This image is still used by a piece of content.")
    client.storage.from_(current_app.config["STORAGE_BUCKET"]).remove(
        [image["storage_path"]]
    )
    client.table("images").delete().eq("id", number).execute()
    return jsonify({"message": "Image deleted.", "id": number})
