from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id, request_body
from app.schemas import parse_author, parse_book
from app.services.content import serialize_author, serialize_book
from app.services.db import image_exists, one_row, rows, unique_slug
from app.services.public_helpers import post_list_data
from app.services.content import pagination, pagination_meta
from app.services.db import add_search

content = Blueprint("admin_content", __name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@content.get("/books")
def list_books():
    page = pagination(request.args, 20, 100)
    query = get_database_client().table("books").select("*", count="exact")
    status = request.args.get("status", "").strip()
    if status:
        query = query.eq("status", status)
    search = request.args.get("q", "").strip()[:200]
    if search:
        query = add_search(query, ("title", "subtitle", "synopsis"), search)
    result = (
        query.order("created_at", desc=True)
        .order("id", desc=True)
        .range(page["offset"], page["offset"] + page["per_page"] - 1)
        .execute()
    )
    return jsonify(
        {
            "items": [serialize_book(row) for row in result.data or []],
            "pagination": pagination_meta(
                page["page"], page["per_page"], int(result.count or 0)
            ),
        }
    )


@content.get("/books/<book_id>")
def get_book(book_id: str):
    number = path_id(book_id, "Book not found.")
    book = one_row("books", {"id": number})
    if not book:
        raise HttpError(404, "Book not found.")
    return jsonify({"book": serialize_book(book)})


@content.post("/books")
def create_book():
    data = parse_book(request_body())
    image_exists(data["cover_image_id"])
    inserted = rows(
        get_database_client()
        .table("books")
        .insert({**data, "created_at": _now(), "updated_at": _now()})
        .execute()
    )
    return jsonify({"book": serialize_book(inserted[0])}), 201


@content.put("/books/<book_id>")
def update_book(book_id: str):
    number = path_id(book_id, "Book not found.")
    existing = one_row("books", {"id": number})
    if not existing:
        raise HttpError(404, "Book not found.")
    data = parse_book(request_body())
    image_exists(data["cover_image_id"])
    updated = rows(
        get_database_client()
        .table("books")
        .update({**data, "updated_at": _now()})
        .eq("id", number)
        .execute()
    )
    if not updated:
        raise HttpError(404, "Book not found.")
    if existing.get("cover_image_id") and existing["cover_image_id"] != data["cover_image_id"]:
        from app.services.db import prune_image

        prune_image(existing["cover_image_id"])
    return jsonify({"book": serialize_book(updated[0])})


@content.delete("/books/<book_id>")
def delete_book(book_id: str):
    number = path_id(book_id, "Book not found.")
    existing = one_row("books", {"id": number}, "id,cover_image_id")
    if not existing:
        raise HttpError(404, "Book not found.")
    get_database_client().table("books").delete().eq("id", number).execute()
    from app.services.db import prune_image

    prune_image(existing.get("cover_image_id"))
    return jsonify({"message": "Book deleted.", "id": number})


@content.get("/author")
def get_author():
    return jsonify({"author": serialize_author(one_row("author_profile", {"id": 1}))})


@content.put("/author")
def update_author():
    data = parse_author(request_body())
    image_exists(data["profile_image_id"], "profile_image_id")
    existing = one_row("author_profile", {"id": 1}, "profile_image_id")
    social_links = {
        key: value.strip()
        for key, value in data["social_links"].items()
        if isinstance(value, str) and value.strip()
    }
    updated = rows(
        get_database_client()
        .table("author_profile")
        .upsert(
            {
                "id": 1,
                **{key: value for key, value in data.items() if key != "social_links"},
                "social_links": social_links,
                "updated_at": _now(),
            },
            on_conflict="id",
        )
        .execute()
    )
    if not updated:
        updated = rows(
            get_database_client().table("author_profile").select("*").eq("id", 1).limit(1).execute()
        )
    if not updated:
        raise HttpError(404, "Author not found.")
    if (
        existing
        and existing.get("profile_image_id")
        and existing["profile_image_id"] != data["profile_image_id"]
    ):
        from app.services.db import prune_image

        prune_image(existing["profile_image_id"])
    return jsonify({"author": serialize_author(updated[0])})
