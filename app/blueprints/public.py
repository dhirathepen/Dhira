from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, make_response, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id, request_body
from app.schemas import parse_contact
from app.security import consume_contact_attempt, hash_ip
from app.services.content import (
    date_only,
    pagination,
    pagination_meta,
    serialize_author,
    serialize_book,
    serialize_category,
)
from app.services.db import add_search, all_pages, one_row, rows
from app.services.public_helpers import post_list_data

public = Blueprint("public", __name__)

POST_LIST_COLUMNS = (
    "id,slug,title,subtitle,excerpt,footer_note,type,status,featured,published_on,"
    "cover_image_id,reading_minutes,created_at,updated_at,category_id"
)


def _add_post_search(query, term: str, include_content: bool):
    fields = ("title", "subtitle", "excerpt", "footer_note")
    if include_content:
        fields += ("content",)
    return add_search(query, fields, term)


@public.get("/posts")
def list_posts():
    page = pagination(request.args, 9, 50)
    client = get_database_client()
    query = client.table("posts").select(POST_LIST_COLUMNS, count="exact").eq(
        "status", "published"
    )
    category = request.args.get("category", "").strip().lower()
    if category:
        category_row = one_row("categories", {"slug": category}, "id")
        if not category_row:
            return jsonify(
                {
                    "items": [],
                    "pagination": pagination_meta(page["page"], page["per_page"], 0),
                }
            )
        query = query.eq("category_id", category_row["id"])
    post_type = request.args.get("type", "").strip().lower()
    if post_type in {"poem", "article"}:
        query = query.eq("type", post_type)
    featured = request.args.get("featured", "").lower()
    if featured in {"true", "1"}:
        query = query.eq("featured", True)
    tag = request.args.get("tag", "").strip().lower()
    if tag:
        tag_row = one_row("tags", {"slug": tag}, "id")
        links = rows(
            client.table("post_tags").select("post_id").eq(
                "tag_id", tag_row["id"] if tag_row else -1
            ).execute()
        )
        post_ids = list({item["post_id"] for item in links})
        if not post_ids:
            return jsonify(
                {
                    "items": [],
                    "pagination": pagination_meta(page["page"], page["per_page"], 0),
                }
            )
        query = query.in_("id", post_ids)
    search = request.args.get("q", "").strip()[:200]
    if search:
        query = _add_post_search(query, search, True)

    query = query.order("published_on", desc=True, nullsfirst=False).order("id", desc=True)
    result = query.range(page["offset"], page["offset"] + page["per_page"] - 1).execute()
    items = post_list_data(result.data or [])
    total = int(result.count or 0)
    return jsonify(
        {
            "items": items,
            "pagination": pagination_meta(page["page"], page["per_page"], total),
        }
    )


@public.get("/posts/<slug>")
def post_detail(slug: str):
    slug = slug.strip()
    if not re.fullmatch(r"[a-z0-9-]{1,100}", slug):
        raise HttpError(404, "That piece could not be found.")
    client = get_database_client()
    result = (
        client.table("posts")
        .select(f"{POST_LIST_COLUMNS},content")
        .eq("slug", slug)
        .eq("status", "published")
        .limit(1)
        .execute()
    )
    post_rows = result.data or []
    if not post_rows:
        raise HttpError(404, "That piece could not be found.")
    row = post_rows[0]
    post = post_list_data([row], True)[0]
    published_on = date_only(row.get("published_on"))
    post_id = row["id"]

    newer_query = client.table("posts").select("slug,title").eq("status", "published")
    older_query = client.table("posts").select("slug,title").eq("status", "published")
    if published_on:
        newer_query = newer_query.or_(
            f"published_on.gt.{published_on},and(published_on.eq.{published_on},id.gt.{post_id})"
        ).order("published_on").order("id")
        older_query = older_query.or_(
            f"published_on.lt.{published_on},and(published_on.eq.{published_on},id.lt.{post_id})"
        ).order("published_on", desc=True, nullsfirst=False).order("id", desc=True)
    else:
        newer_query = older_query = None
    newer_rows = rows(newer_query.limit(1).execute()) if newer_query else []
    older_rows = rows(older_query.limit(1).execute()) if older_query else []
    return jsonify(
        {
            "post": post,
            "newer": newer_rows[0] if newer_rows else None,
            "older": older_rows[0] if older_rows else None,
        }
    )


@public.get("/categories")
def list_categories():
    client = get_database_client()
    categories = rows(
        client
        .table("categories")
        .select("id,name,slug,description,sort_order")
        .order("sort_order")
        .order("name")
        .execute()
    )
    post_rows = all_pages(
        client.table("posts").select("category_id").eq("status", "published")
    )
    counts: dict[int, int] = {}
    for post in post_rows:
        counts[post["category_id"]] = counts.get(post["category_id"], 0) + 1
    items = []
    for category in categories:
        category["post_count"] = counts.get(category["id"], 0)
        items.append(serialize_category(category))
    return jsonify({"items": items})


@public.get("/tags")
def list_tags():
    client = get_database_client()
    relations = all_pages(
        client.table("post_tags")
        .select("tag_id,tags!inner(id,name,slug),posts!inner(status)")
        .eq("posts.status", "published")
    )
    counts: dict[int, int] = {}
    tags: dict[int, dict] = {}
    for row in relations:
        tag = row["tags"]
        if isinstance(tag, list):
            tag = tag[0] if tag else None
        if tag:
            tags[tag["id"]] = {
                "id": tag["id"],
                "name": tag["name"],
                "slug": tag["slug"],
            }
            counts[tag["id"]] = counts.get(tag["id"], 0) + 1
    items = [
        {**tag, "post_count": counts[tag_id]}
        for tag_id, tag in tags.items()
    ]
    items.sort(key=lambda tag: tag["name"])
    return jsonify({"items": items})


def _books_response(admin: bool):
    page = pagination(request.args, 20 if admin else 12, 100 if admin else 50)
    query = get_database_client().table("books").select("*", count="exact")
    status = request.args.get("status", "").strip()
    if status:
        query = query.eq("status", status)
    search = request.args.get("q", "").strip()[:200]
    if search:
        query = add_search(query, ("title", "subtitle", "synopsis"), search)
    query = query.order("created_at", desc=True).order("id", desc=True)
    result = query.range(page["offset"], page["offset"] + page["per_page"] - 1).execute()
    return {
        "items": [serialize_book(row) for row in result.data or []],
        "pagination": pagination_meta(page["page"], page["per_page"], int(result.count or 0)),
    }


@public.get("/books")
def list_books():
    return jsonify(_books_response(False))


@public.get("/books/<book_id>")
def book_detail(book_id: str):
    book_number = path_id(book_id, "Book not found.")
    book = one_row("books", {"id": book_number})
    if not book:
        raise HttpError(404, "Book not found.")
    return jsonify({"book": serialize_book(book)})


@public.get("/author")
def author():
    return jsonify({"author": serialize_author(one_row("author_profile", {"id": 1}))})


@public.post("/contact")
def contact():
    if not consume_contact_attempt():
        raise HttpError(
            429,
            "Too many messages from this connection. Please try again in an hour.",
        )
    body = request_body()
    if isinstance(body.get("website"), str) and body["website"].strip():
        raise HttpError(400, "Your message could not be sent. Please try again.")
    data = parse_contact(body)
    ip_hash = hash_ip(request.remote_addr)
    client = get_database_client()
    current_time = datetime.now(timezone.utc)
    hourly = (
        client.table("messages")
        .select("id", count="exact", head=True)
        .eq("ip_hash", ip_hash)
        .gt("created_at", (current_time - timedelta(minutes=60)).isoformat())
        .execute()
    )
    if int(hourly.count or 0) >= 5:
        raise HttpError(
            429,
            "You have sent several messages recently. Please try again later.",
        )

    recent = rows(
        client.table("messages")
        .select("id,subject,message")
        .eq("ip_hash", ip_hash)
        .gt("created_at", (current_time - timedelta(minutes=10)).isoformat())
        .execute()
    )
    if any(
        row["subject"].lower() == data["subject"].lower()
        and row["message"] == data["message"]
        for row in recent
    ):
        return jsonify(
            {
                "message": "Thank you — your message has already reached me. I will write back soon."
            }
        ), 201

    client.table("messages").insert(
        {
            **data,
            "ip_hash": ip_hash,
            "user_agent": request.headers.get("User-Agent", "")[:300],
        }
    ).execute()
    return jsonify(
        {
            "message": "Thank you for writing. Your message has reached me — I will write back soon."
        }
    ), 201


@public.get("/images/<image_id>")
def image(image_id: str):
    image_number = path_id(image_id, "Image not found.")
    row = one_row("images", {"id": image_number})
    if not row:
        raise HttpError(404, "Image not found.")
    etag = f'"img-{row["id"]}-{str(row["checksum"])[:16]}"'
    if request.headers.get("If-None-Match") == etag:
        response = make_response("", 304)
    else:
        data = (
            get_database_client()
            .storage.from_(current_app.config["STORAGE_BUCKET"])
            .download(row["storage_path"])
        )
        response = make_response(data)
        response.headers["Content-Type"] = row["mime_type"]
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    response.headers["ETag"] = etag
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", str(row["filename"]))[:120]
    response.headers["Content-Disposition"] = f'inline; filename="{filename}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
