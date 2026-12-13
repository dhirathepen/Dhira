from __future__ import annotations

from flask import Blueprint, g, jsonify

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.security import require_admin
from app.services.db import rows

admin = Blueprint("admin", __name__)


@admin.before_request
def enforce_admin():
    if not getattr(g, "admin", None):
        raise HttpError(401, "Please sign in to continue.")


@admin.get("/stats")
@require_admin
def stats():
    client = get_database_client()
    counts_response = client.rpc("admin_dashboard_counts").execute()
    counts = counts_response.data or {}
    if isinstance(counts, list):
        counts = counts[0] if counts else {}
    recent_post_rows = rows(
        client.table("posts")
        .select("id,title,slug,status,type,updated_at,category_id")
        .order("updated_at", desc=True)
        .order("id", desc=True)
        .limit(5)
        .execute()
    )
    categories = {}
    if recent_post_rows:
        category_rows = rows(
            client.table("categories")
            .select("id,name")
            .in_("id", list({row["category_id"] for row in recent_post_rows}))
            .execute()
        )
        categories = {row["id"]: row["name"] for row in category_rows}
    recent_posts = [
        {
            "id": row["id"],
            "title": row["title"],
            "slug": row["slug"],
            "status": row["status"],
            "type": row["type"],
            "updated_at": row["updated_at"],
            "category_name": categories.get(row["category_id"]),
        }
        for row in recent_post_rows
    ]
    recent_messages = rows(
        client.table("messages")
        .select("id,name,email,subject,is_read,created_at")
        .order("created_at", desc=True)
        .order("id", desc=True)
        .limit(5)
        .execute()
    )
    return jsonify(
        {
            "stats": {
                "published_posts": int(counts.get("published_posts", 0)),
                "draft_posts": int(counts.get("draft_posts", 0)),
                "published_poems": int(counts.get("published_poems", 0)),
                "published_articles": int(counts.get("published_articles", 0)),
                "books_total": int(counts.get("books_total", 0)),
                "messages_total": int(counts.get("messages_total", 0)),
                "messages_unread": int(counts.get("messages_unread", 0)),
            },
            "recent_posts": recent_posts,
            "recent_messages": recent_messages,
        }
    )


from app.blueprints.admin.posts import posts
from app.blueprints.admin.categories import categories
from app.blueprints.admin.content import content
from app.blueprints.admin.messages import messages
from app.blueprints.admin.uploads import uploads

admin.register_blueprint(posts, url_prefix="/posts")
admin.register_blueprint(categories, url_prefix="/categories")
admin.register_blueprint(content)
admin.register_blueprint(messages, url_prefix="/messages")
admin.register_blueprint(uploads, url_prefix="/uploads")
