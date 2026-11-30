#!/usr/bin/env python3
"""Copy the existing SQLite site data into Supabase. Run once after SQL migrations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()


TABLE_ORDER = (
    "admins",
    "categories",
    "tags",
    "images",
    "posts",
    "post_tags",
    "books",
    "author_profile",
    "messages",
    "sessions",
)
UPLOAD_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "site-images")
BATCH_SIZE = 100


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite",
        type=Path,
        default=Path(os.getenv("SOURCE_SQLITE_PATH", "backend/data/dhira.sqlite")),
        help="Path to the source SQLite database (default: backend/data/dhira.sqlite)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report source row counts without connecting to Supabase or copying data.",
    )
    return parser.parse_args()


def table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            "select name from sqlite_master where type = 'table' and name not like 'sqlite_%'"
        )
    }


def rows_for(connection: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    order = "post_id, tag_id" if table == "post_tags" else "id"
    return [
        dict(row)
        for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY {order}')
    ]


def json_social_links(value: Any) -> Any:
    if value is None or value == "":
        return {}
    if isinstance(value, str):
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
        raise ValueError("author_profile.social_links must contain a JSON object")
    if isinstance(value, dict):
        return value
    raise ValueError("author_profile.social_links must contain a JSON object")


def normalize_row(table: str, row: dict[str, Any]) -> dict[str, Any]:
    normalized = {
        key: (value.decode("utf-8") if isinstance(value, bytes) else value)
        for key, value in row.items()
        if key != "data"
    }
    if table == "author_profile":
        normalized["social_links"] = json_social_links(row.get("social_links"))
    return normalized


def write_batches(client: Any, table: str, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    conflict = "post_id,tag_id" if table == "post_tags" else "id"
    for offset in range(0, len(records), BATCH_SIZE):
        client.table(table).upsert(
            records[offset : offset + BATCH_SIZE],
            on_conflict=conflict,
        ).execute()


def upload_images(client: Any, images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    metadata = []
    bucket = client.storage.from_(UPLOAD_BUCKET)
    for image in images:
        data = image["data"]
        checksum = hashlib.sha256(data).hexdigest()
        if checksum != image["checksum"]:
            raise ValueError(f"Image {image['id']} checksum does not match its stored bytes")

        filename = Path(image["filename"]).name
        storage_path = f"images/{image['id']}/{filename}"
        bucket.upload(
            storage_path,
            data,
            file_options={
                "content-type": image["mime_type"],
                "upsert": "true",
            },
        )
        metadata.append(
            {
                "id": image["id"],
                "filename": image["filename"],
                "mime_type": image["mime_type"],
                "byte_size": image["byte_size"],
                "checksum": image["checksum"],
                "storage_path": storage_path,
                "created_at": image["created_at"],
            }
        )
    return metadata


def source_rows(connection: sqlite3.Connection, available: set[str], table: str) -> list[dict[str, Any]]:
    if table not in available:
        return []
    return rows_for(connection, table)


def legacy_books(connection: sqlite3.Connection, available: set[str]) -> list[dict[str, Any]]:
    if "books" in available and rows_for(connection, "books"):
        return []
    if "book_info" not in available:
        return []
    fields = (
        "id",
        "title",
        "subtitle",
        "introduction",
        "synopsis",
        "progress_percent",
        "progress_note",
        "status",
        "release_date",
        "cover_image_id",
        "created_at",
        "updated_at",
    )
    return [
        {field: row.get(field) for field in fields}
        for row in rows_for(connection, "book_info")
    ]


def main() -> int:
    args = parse_args()
    if not args.sqlite.is_file():
        raise FileNotFoundError(f"SQLite source database does not exist: {args.sqlite}")

    connection = sqlite3.connect(f"{args.sqlite.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        available = table_names(connection)
        datasets = {
            table: source_rows(connection, available, table)
            for table in TABLE_ORDER
            if table != "images"
        }
        datasets["books"] = legacy_books(connection, available) or datasets["books"]
        image_rows = source_rows(connection, available, "images")
        print("Source row counts:")
        for table in TABLE_ORDER:
            count = len(image_rows) if table == "images" else len(datasets.get(table, []))
            print(f"  {table}: {count}")

        if args.dry_run:
            return 0

        url = os.getenv("SUPABASE_URL", "").strip()
        service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not service_key:
            raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before importing.")

        from supabase import create_client

        client = create_client(url, service_key)
        datasets["images"] = upload_images(client, image_rows)

        for table in TABLE_ORDER:
            records = [normalize_row(table, row) for row in datasets.get(table, [])]
            write_batches(client, table, records)
            print(f"Imported {len(records)} {table} row(s).")

        client.rpc("sync_identity_sequences").execute()
        print("Identity sequences synchronized.")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Data migration failed: {error}", file=sys.stderr)
        raise
