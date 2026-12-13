from __future__ import annotations

from typing import Any

from flask import current_app

from app.extensions import get_database_client


def rows(response: Any) -> list[dict[str, Any]]:
    return response.data or []


def all_rows(table: str, columns: str = "*") -> list[dict[str, Any]]:
    return rows(get_database_client().table(table).select(columns).execute())


def one_row(table: str, filters: dict[str, Any], columns: str = "*") -> dict[str, Any] | None:
    query = get_database_client().table(table).select(columns)
    for key, value in filters.items():
        query = query.eq(key, value)
    result = rows(query.limit(1).execute())
    return result[0] if result else None


def count_rows(table: str, filters: dict[str, Any] | None = None) -> int:
    query = get_database_client().table(table).select("id", count="exact", head=True)
    for key, value in (filters or {}).items():
        query = query.eq(key, value)
    return int(query.execute().count or 0)


def add_search(query: Any, columns: tuple[str, ...], term: str) -> Any:
    escaped = (
        term.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
        .replace('"', '\\"')
    )
    filters = ",".join(f'{column}.ilike."%{escaped}%"' for column in columns)
    return query.or_(filters)


def page_query(query: Any, offset: int, per_page: int) -> list[dict[str, Any]]:
    return rows(query.range(offset, offset + per_page - 1).execute())


def all_pages(query: Any, batch_size: int = 1000) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = rows(query.range(offset, offset + batch_size - 1).execute())
        result.extend(page)
        if len(page) < batch_size:
            return result
        offset += batch_size


def unique_slug(table: str, desired: str, ignore_id: int | None = None) -> str:
    from app.services.content import slugify
    import time

    base = slugify(desired) or f"entry-{int(time.time() * 1000):x}"
    candidate = base
    for suffix in range(2, 500):
        query = get_database_client().table(table).select("id").eq("slug", candidate)
        if ignore_id is not None:
            query = query.neq("id", ignore_id)
        if not rows(query.limit(1).execute()):
            return candidate
        candidate = f"{base}-{suffix}"[:90]
    return f"{base}-{int(time.time() * 1000):x}"


def image_exists(image_id: int | None, field: str = "cover_image_id") -> None:
    if image_id is None:
        return
    if one_row("images", {"id": image_id}, "id") is None:
        from app.exceptions import HttpError

        raise HttpError(
            400,
            "That image no longer exists. Please upload it again.",
            {field: "That image no longer exists. Please upload it again."},
        )


def prune_image(image_id: int | None) -> None:
    if image_id is None:
        return
    client = get_database_client()
    references = (
        ("posts", "cover_image_id"),
        ("books", "cover_image_id"),
        ("author_profile", "profile_image_id"),
    )
    for table, field in references:
        if rows(client.table(table).select("id").eq(field, image_id).limit(1).execute()):
            return
    image = one_row("images", {"id": image_id})
    if image:
        client.storage.from_(current_app.config["STORAGE_BUCKET"]).remove(
            [image["storage_path"]]
        )
        client.table("images").delete().eq("id", image_id).execute()
