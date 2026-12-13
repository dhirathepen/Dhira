from __future__ import annotations

from app.extensions import get_database_client
from app.services.content import serialize_post
from app.services.db import rows


def _category_map(category_ids: list[int]) -> dict[int, dict]:
    if not category_ids:
        return {}
    found = rows(
        get_database_client()
        .table("categories")
        .select("id,name,slug")
        .in_("id", list(set(category_ids)))
        .execute()
    )
    return {
        row["id"]: {"id": row["id"], "name": row["name"], "slug": row["slug"]}
        for row in found
    }


def _tag_map(post_ids: list[int]) -> dict[int, list[dict]]:
    if not post_ids:
        return {}
    client = get_database_client()
    relations = rows(
        client.table("post_tags")
        .select("post_id,tag_id")
        .in_("post_id", post_ids)
        .execute()
    )
    tag_ids = list({row["tag_id"] for row in relations})
    tags = (
        rows(
            client.table("tags")
            .select("id,name,slug")
            .in_("id", tag_ids)
            .execute()
        )
        if tag_ids
        else []
    )
    tag_by_id = {tag["id"]: tag for tag in tags}
    result: dict[int, list[dict]] = {}
    for relation in relations:
        tag = tag_by_id.get(relation["tag_id"])
        if tag:
            result.setdefault(relation["post_id"], []).append(tag)
    for values in result.values():
        values.sort(key=lambda tag: tag["name"])
    return result


def post_list_data(post_rows: list[dict], include_content: bool = False) -> list[dict]:
    category_map = _category_map([row["category_id"] for row in post_rows])
    tag_map = _tag_map([row["id"] for row in post_rows])
    return [
        serialize_post(
            row,
            tag_map.get(row["id"], []),
            category_map.get(row["category_id"]),
            include_content,
        )
        for row in post_rows
    ]


def post_detail_data(row: dict) -> dict:
    return post_list_data([row], True)[0]


def sync_tags(post_id: int, tags: list[dict[str, str]]) -> None:
    get_database_client().rpc(
        "sync_post_tags",
        {"p_post_id": post_id, "p_names": tags},
    ).execute()
