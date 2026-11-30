from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime
from typing import Any


def parse_int(value: Any, default: int) -> int:
    match = re.match(r"^\s*([+-]?\d+)", str(value or ""))
    if not match:
        return default
    try:
        return int(match.group(1))
    except ValueError:
        return default


def pagination(query: Any, default_per_page: int, maximum: int) -> dict[str, int]:
    page = parse_int(query.get("page"), 1)
    per_page = parse_int(query.get("per_page"), default_per_page)
    page = page if page > 0 else 1
    per_page = min(per_page, maximum) if per_page > 0 else default_per_page
    return {
        "page": page,
        "per_page": per_page,
        "offset": (page - 1) * per_page,
    }


def pagination_meta(page: int, per_page: int, total: int) -> dict[str, Any]:
    total_pages = max(1, math.ceil(total / per_page))
    return {
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
    }


def slugify(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower().replace("'", "").replace("’", "").replace('"', "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80]


def reading_minutes(content: str) -> int:
    words = len(str(content or "").strip().split())
    return max(1, math.ceil(words / 200))


def derive_excerpt(content: str, maximum: int = 180) -> str:
    flat = re.sub(r"\s+", " ", str(content or "")).strip()
    if len(flat) <= maximum:
        return flat
    excerpt = flat[:maximum]
    last_space = excerpt.rfind(" ")
    if last_space > 120:
        excerpt = excerpt[:last_space]
    return f"{excerpt.strip()}…"


def date_only(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    return str(value)[:10]


def image_ref(image_id: Any) -> dict[str, Any] | None:
    if not image_id:
        return None
    return {"id": int(image_id), "url": f"/api/images/{image_id}"}


def serialize_post(
    row: dict[str, Any],
    tags: list[dict[str, Any]],
    category: dict[str, Any] | None,
    include_content: bool = False,
) -> dict[str, Any]:
    result = {
        "id": row["id"],
        "slug": row["slug"],
        "title": row["title"],
        "subtitle": row.get("subtitle") or "",
        "excerpt": row.get("excerpt") or "",
        "footer_note": row.get("footer_note") or "",
        "type": row["type"],
        "status": row["status"],
        "featured": bool(row.get("featured")),
        "published_on": date_only(row.get("published_on")),
        "category": category,
        "tags": tags,
        "cover": image_ref(row.get("cover_image_id")),
        "reading_minutes": row.get("reading_minutes") or 1,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }
    if include_content:
        result["content"] = row.get("content")
    return result


def serialize_category(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "description": row.get("description") or "",
        "sort_order": row.get("sort_order") or 0,
    }
    if "post_count" in row:
        result["post_count"] = int(row["post_count"] or 0)
    return result


def serialize_book(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "title": row["title"],
        "subtitle": row.get("subtitle") or "",
        "introduction": row.get("introduction") or "",
        "synopsis": row.get("synopsis") or "",
        "progress_percent": row["progress_percent"],
        "progress_note": row.get("progress_note") or "",
        "status": row["status"],
        "release_date": date_only(row.get("release_date")),
        "cover": image_ref(row.get("cover_image_id")),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def serialize_author(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    links = row.get("social_links") or {}
    if isinstance(links, str):
        import json

        try:
            links = json.loads(links)
        except json.JSONDecodeError:
            links = {}
    return {
        "id": row["id"],
        "name": row["name"],
        "pen_name": row.get("pen_name") or "",
        "tagline": row.get("tagline") or "",
        "introduction": row.get("introduction") or "",
        "biography": row.get("biography") or "",
        "writing_interests": row.get("writing_interests") or "",
        "personal_description": row.get("personal_description") or "",
        "profile_image": image_ref(row.get("profile_image_id")),
        "public_email": row.get("public_email") or None,
        "location": row.get("location") or "",
        "social_links": links,
        "updated_at": row.get("updated_at"),
    }


def serialize_message(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "subject": row["subject"],
        "message": row["message"],
        "category": row["category"],
        "is_read": bool(row["is_read"]),
        "read_at": row.get("read_at"),
        "created_at": row.get("created_at"),
    }
