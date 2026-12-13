from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.http import path_id, request_body
from app.schemas import parse_message_update
from app.services.content import pagination, pagination_meta, serialize_message
from app.services.db import add_search, rows

messages = Blueprint("admin_messages", __name__)


@messages.get("")
def list_messages():
    page = pagination(request.args, 20, 100)
    client = get_database_client()
    query = client.table("messages").select("*", count="exact")
    status = request.args.get("status", "").strip()
    if status == "unread":
        query = query.eq("is_read", False)
    elif status == "read":
        query = query.eq("is_read", True)
    category = request.args.get("category", "").strip()
    if category:
        query = query.eq("category", category)
    search = request.args.get("q", "").strip()[:200]
    if search:
        query = add_search(query, ("name", "email", "subject", "message"), search)
    result = (
        query.order("created_at", desc=True)
        .order("id", desc=True)
        .range(page["offset"], page["offset"] + page["per_page"] - 1)
        .execute()
    )
    counts_response = client.table("messages").select(
        "id", count="exact", head=True
    ).execute()
    unread_response = (
        client.table("messages")
        .select("id", count="exact", head=True)
        .eq("is_read", False)
        .execute()
    )
    items = []
    for row in result.data or []:
        message = row.get("message") or ""
        items.append(
            {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "subject": row["subject"],
                "category": row["category"],
                "is_read": bool(row["is_read"]),
                "read_at": row.get("read_at"),
                "created_at": row.get("created_at"),
                "preview": message[:220],
                "message_length": len(message.encode("utf-16-le")) // 2,
            }
        )
    return jsonify(
        {
            "items": items,
            "counts": {
                "total": int(counts_response.count or 0),
                "unread": int(unread_response.count or 0),
            },
            "pagination": pagination_meta(
                page["page"], page["per_page"], int(result.count or 0)
            ),
        }
    )


@messages.get("/<message_id>")
def get_message(message_id: str):
    number = path_id(message_id, "Message not found.")
    client = get_database_client()
    found = rows(client.table("messages").select("*").eq("id", number).limit(1).execute())
    if not found:
        raise HttpError(404, "Message not found.")
    row = found[0]
    if not row["is_read"]:
        updated = rows(
            client.table("messages")
            .update({"is_read": True, "read_at": datetime.now(timezone.utc).isoformat()})
            .eq("id", number)
            .execute()
        )
        if not updated:
            raise HttpError(404, "Message not found.")
        row = updated[0]
    return jsonify({"message": serialize_message(row)})


@messages.patch("/<message_id>")
def update_message(message_id: str):
    number = path_id(message_id, "Message not found.")
    data = parse_message_update(request_body())
    client = get_database_client()
    exists = rows(client.table("messages").select("id").eq("id", number).limit(1).execute())
    if not exists:
        raise HttpError(404, "Message not found.")
    updated = rows(
        client.table("messages")
        .update(
            {
                "is_read": data["is_read"],
                "read_at": datetime.now(timezone.utc).isoformat()
                if data["is_read"]
                else None,
            }
        )
        .eq("id", number)
        .execute()
    )
    if not updated:
        raise HttpError(404, "Message not found.")
    return jsonify({"message": serialize_message(updated[0])})


@messages.delete("/<message_id>")
def delete_message(message_id: str):
    number = path_id(message_id, "Message not found.")
    client = get_database_client()
    if not rows(client.table("messages").select("id").eq("id", number).limit(1).execute()):
        raise HttpError(404, "Message not found.")
    client.table("messages").delete().eq("id", number).execute()
    return jsonify({"message": "Message deleted.", "id": number})
