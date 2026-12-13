from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id, request_body
from app.schemas import parse_post, parse_post_status
from app.services.content import (
    derive_excerpt,
    pagination,
    pagination_meta,
    reading_minutes,
)
from app.services.db import add_search, image_exists, one_row, rows, unique_slug
from app.services.public_helpers import post_detail_data, post_list_data, sync_tags

posts = Blueprint("admin_posts", __name__)

LIST_COLUMNS = (
    "id,slug,title,subtitle,excerpt,footer_note,type,status,featured,published_on,"
    "cover_image_id,reading_minutes,created_at,updated_at,category_id"
)


def _detail(post_id: int) -> dict | None:
    row = one_row("posts", {"id": post_id})
    if not row:
        return None
    return post_detail_data(row)


@posts.get("")
def list_posts():
    page = pagination(request.args, 20, 100)
    query = get_database_client().table("posts").select(LIST_COLUMNS, count="exact")
    status = request.args.get("status", "").strip()
    if status in {"draft", "published"}:
        query = query.eq("status", status)
    category = request.args.get("category", "").strip()
    if category:
        category_row = one_row("categories", {"slug": category}, "id")
        if not category_row:
            return jsonify(
                {"items": [], "pagination": pagination_meta(page["page"], page["per_page"], 0)}
            )
        query = query.eq("category_id", category_row["id"])
    post_type = request.args.get("type", "").strip()
    if post_type in {"poem", "article"}:
        query = query.eq("type", post_type)
    search = request.args.get("q", "").strip()[:200]
    if search:
        query = add_search(query, ("title", "subtitle", "excerpt", "footer_note"), search)
    query = query.order("updated_at", desc=True).order("id", desc=True)
    result = query.range(page["offset"], page["offset"] + page["per_page"] - 1).execute()
    items = post_list_data(result.data or [])
    return jsonify(
        {
            "items": items,
            "pagination": pagination_meta(
                page["page"], page["per_page"], int(result.count or 0)
            ),
        }
    )


@posts.get("/<post_id>")
def get_post(post_id: str):
    number = path_id(post_id, "Post not found.")
    detail = _detail(number)
    if not detail:
        raise HttpError(404, "Post not found.")
    return jsonify({"post": detail})


def _resolve_category(category_id: int | None) -> int:
    client = get_database_client()
    if category_id is not None:
        category = one_row("categories", {"id": category_id}, "id")
        if not category:
            raise HttpError(400, "Choose an existing category.", {"category_id": "Choose an existing category."})
        return category["id"]
    preferred = one_row("categories", {"slug": "wits"}, "id")
    if preferred:
        return preferred["id"]
    fallback = rows(
        client.table("categories").select("id").order("sort_order").order("id").limit(1).execute()
    )
    if not fallback:
        raise HttpError(
            400,
            "No writing category is available. Please add one first.",
            {"category_id": "No writing category is available. Please add one first."},
        )
    return fallback[0]["id"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _tags_payload(names: list[str]) -> list[dict[str, str]]:
    import time

    from app.services.content import slugify

    tags = []
    for name in names:
        slug = slugify(name)
        if not slug:
            slug = f"tag-{int(time.time() * 1000):x}"
        tags.append({"name": name, "slug": slug})
    return tags


@posts.post("")
def create_post():
    data = parse_post(request_body())
    category_id = _resolve_category(data["category_id"])
    image_exists(data["cover_image_id"])
    slug = unique_slug("posts", data["slug"] or data["title"])
    published_on = (
        data["published_on"]
        or _today()
        if data["status"] == "published"
        else data["published_on"]
    )
    payload = {
        "slug": slug,
        "title": data["title"],
        "subtitle": data["subtitle"],
        "content": data["content"],
        "footer_note": data["footer_note"],
        "excerpt": data["excerpt"] or derive_excerpt(data["content"]),
        "category_id": category_id,
        "type": data["type"],
        "status": data["status"],
        "featured": data["featured"],
        "cover_image_id": data["cover_image_id"],
        "published_on": published_on,
        "reading_minutes": reading_minutes(data["content"]),
        "created_at": _now(),
        "updated_at": _now(),
    }
    inserted = rows(get_database_client().table("posts").insert(payload).execute())
    if not inserted:
        raise HttpError(500, "The post could not be created.")
    post_id = inserted[0]["id"]
    sync_tags(post_id, _tags_payload(data["tags"]))
    detail = _detail(post_id)
    return jsonify({"post": detail}), 201


@posts.put("/<post_id>")
def update_post(post_id: str):
    number = path_id(post_id, "Post not found.")
    existing = one_row("posts", {"id": number})
    if not existing:
        raise HttpError(404, "Post not found.")
    data = parse_post(request_body())
    category_id = _resolve_category(data["category_id"])
    image_exists(data["cover_image_id"])
    slug = unique_slug("posts", data["slug"] or data["title"], number)
    excerpt = data["excerpt"] or derive_excerpt(data["content"])
    published_on = data["published_on"]
    if data["status"] == "published" and not published_on:
        published_on = existing.get("published_on") or _today()
    updated = rows(
        get_database_client()
        .table("posts")
        .update(
            {
                "slug": slug,
                "title": data["title"],
                "subtitle": data["subtitle"],
                "content": data["content"],
                "footer_note": data["footer_note"],
                "excerpt": excerpt,
                "category_id": category_id,
                "type": data["type"],
                "status": data["status"],
                "featured": data["featured"],
                "cover_image_id": data["cover_image_id"],
                "published_on": published_on,
                "reading_minutes": reading_minutes(data["content"]),
                "updated_at": _now(),
            }
        )
        .eq("id", number)
        .execute()
    )
    if not updated:
        raise HttpError(404, "Post not found.")
    sync_tags(number, _tags_payload(data["tags"]))
    if existing.get("cover_image_id") and existing["cover_image_id"] != data["cover_image_id"]:
        from app.services.db import prune_image

        prune_image(existing["cover_image_id"])
    return jsonify({"post": _detail(number)})


@posts.patch("/<post_id>/status")
def update_post_status(post_id: str):
    number = path_id(post_id, "Post not found.")
    existing = one_row("posts", {"id": number})
    if not existing:
        raise HttpError(404, "Post not found.")
    data = parse_post_status(request_body())
    update = {"status": data["status"], "updated_at": _now()}
    if data["status"] == "published" and not existing.get("published_on"):
        update["published_on"] = _today()
    row = rows(
        get_database_client()
        .table("posts")
        .update(update)
        .eq("id", number)
        .execute()
    )
    if not row:
        raise HttpError(404, "Post not found.")
    row = {key: row[0].get(key) for key in ("id", "slug", "status", "published_on")}
    return jsonify({"post": row})


@posts.delete("/<post_id>")
def delete_post(post_id: str):
    number = path_id(post_id, "Post not found.")
    existing = one_row("posts", {"id": number}, "id,cover_image_id")
    if not existing:
        raise HttpError(404, "Post not found.")
    get_database_client().table("posts").delete().eq("id", number).execute()
    from app.services.db import prune_image

    prune_image(existing.get("cover_image_id"))
    return jsonify({"message": "Post deleted.", "id": number})


@posts.post("/<post_id>/duplicate")
def duplicate_post(post_id: str):
    number = path_id(post_id, "Post not found.")
    source = one_row("posts", {"id": number})
    if not source:
        raise HttpError(404, "Post not found.")
    tag_links = rows(
        get_database_client().table("post_tags").select("tag_id").eq("post_id", number).execute()
    )
    source_tags = rows(
        get_database_client()
        .table("tags")
        .select("name")
        .in_("id", [item["tag_id"] for item in tag_links])
        .execute()
    ) if tag_links else []
    payload = {
        "slug": unique_slug("posts", f'{source["slug"]}-copy'),
        "title": f'{source["title"]} (copy)',
        "subtitle": source.get("subtitle") or "",
        "content": source["content"],
        "footer_note": source.get("footer_note") or "",
        "excerpt": source.get("excerpt") or "",
        "category_id": source["category_id"],
        "type": source["type"],
        "status": "draft",
        "featured": False,
        "cover_image_id": source.get("cover_image_id"),
        "published_on": None,
        "reading_minutes": source.get("reading_minutes") or 1,
        "created_at": _now(),
        "updated_at": _now(),
    }
    inserted = rows(get_database_client().table("posts").insert(payload).execute())
    if not inserted:
        raise HttpError(500, "The post could not be duplicated.")
    post_id_new = inserted[0]["id"]
    sync_tags(post_id_new, _tags_payload([tag["name"] for tag in source_tags]))
    return jsonify({"post": _detail(post_id_new)}), 201
