from __future__ import annotations

from flask import Blueprint, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id, request_body
from app.schemas import parse_category
from app.services.content import serialize_category
from app.services.db import all_pages, one_row, rows, unique_slug

categories = Blueprint("admin_categories", __name__)


@categories.get("")
def list_categories():
    client = get_database_client()
    items = rows(
        client.table("categories")
        .select("*")
        .order("sort_order")
        .order("name")
        .execute()
    )
    post_rows = all_pages(client.table("posts").select("category_id,status"))
    counts: dict[int, tuple[int, int]] = {}
    for post in post_rows:
        total, published = counts.get(post["category_id"], (0, 0))
        counts[post["category_id"]] = (
            total + 1,
            published + int(post["status"] == "published"),
        )
    return jsonify(
        {
            "items": [
                {
                    **serialize_category(
                        {
                            **row,
                            "post_count": counts.get(row["id"], (0, 0))[0],
                        }
                    ),
                    "published_count": counts.get(row["id"], (0, 0))[1],
                }
                for row in items
            ]
        }
    )


@categories.post("")
def create_category():
    data = parse_category(request_body())
    slug = unique_slug("categories", data["slug"] or data["name"])
    current = rows(
        get_database_client()
        .table("categories")
        .select("sort_order")
        .order("sort_order", desc=True)
        .limit(1)
        .execute()
    )
    sort_order = int(current[0]["sort_order"] or 0) + 1 if current else 1
    inserted = rows(
        get_database_client()
        .table("categories")
        .insert(
            {
                "slug": slug,
                "name": data["name"],
                "description": data["description"],
                "sort_order": sort_order,
            }
        )
        .execute()
    )
    return jsonify({"category": serialize_category(inserted[0])}), 201


@categories.put("/<category_id>")
def update_category(category_id: str):
    number = path_id(category_id, "Category not found.")
    existing = one_row("categories", {"id": number})
    if not existing:
        raise HttpError(404, "Category not found.")
    data = parse_category(request_body())
    slug = existing["slug"]
    if data["slug"] and data["slug"] != existing["slug"]:
        slug = unique_slug("categories", data["slug"], number)
    updated = rows(
        get_database_client()
        .table("categories")
        .update(
            {
                "name": data["name"],
                "description": data["description"],
                "slug": slug,
            }
        )
        .eq("id", number)
        .execute()
    )
    if not updated:
        raise HttpError(404, "Category not found.")
    return jsonify({"category": serialize_category(updated[0])})


@categories.delete("/<category_id>")
def delete_category(category_id: str):
    number = path_id(category_id, "Category not found.")
    used = get_database_client().table("posts").select("id", count="exact", head=True).eq(
        "category_id", number
    ).execute()
    if int(used.count or 0) > 0:
        raise HttpError(
            409,
            f"This category still holds {used.count} post(s). Move or delete them first.",
        )
    client = get_database_client()
    if not rows(client.table("categories").select("id").eq("id", number).limit(1).execute()):
        raise HttpError(404, "Category not found.")
    client.table("categories").delete().eq("id", number).execute()
    return jsonify({"message": "Category deleted.", "id": number})


@categories.get("/tags/all")
def list_all_tags():
    client = get_database_client()
    tags = rows(client.table("tags").select("id,name,slug").order("name").execute())
    links = all_pages(client.table("post_tags").select("tag_id"))
    counts: dict[int, int] = {}
    for link in links:
        counts[link["tag_id"]] = counts.get(link["tag_id"], 0) + 1
    return jsonify(
        {
            "items": [
                {**tag, "post_count": counts.get(tag["id"], 0)}
                for tag in tags
            ]
        }
    )


@categories.delete("/tags/<tag_id>")
def delete_tag(tag_id: str):
    number = path_id(tag_id, "Tag not found.")
    client = get_database_client()
    if not rows(client.table("tags").select("id").eq("id", number).limit(1).execute()):
        raise HttpError(404, "Tag not found.")
    client.table("tags").delete().eq("id", number).execute()
    return jsonify({"message": "Tag removed.", "id": number})
