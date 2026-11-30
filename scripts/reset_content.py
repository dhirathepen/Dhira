#!/usr/bin/env python3
"""Reset content tables to seeded defaults while keeping admins and messages."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from supabase import create_client

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from app.services.defaults import ensure_defaults


CONTENT_TABLES = ("post_tags", "posts", "books", "author_profile", "categories")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the interactive RESET confirmation.",
    )
    return parser.parse_args()


def reset_content(client) -> None:
    for table in CONTENT_TABLES:
        query = client.table(table).delete()
        query = query.neq("post_id", 0) if table == "post_tags" else query.gt("id", 0)
        query.execute()

    image_rows = []
    offset = 0
    while True:
        page = (
            client.table("images")
            .select("id,storage_path")
            .range(offset, offset + 999)
            .execute()
            .data
            or []
        )
        image_rows.extend(page)
        if len(page) < 1000:
            break
        offset += 1000

    bucket = client.storage.from_(os.getenv("SUPABASE_STORAGE_BUCKET", "site-images"))
    paths = [row["storage_path"] for row in image_rows]
    for offset in range(0, len(paths), 100):
        bucket.remove(paths[offset : offset + 100])
    client.table("images").delete().gt("id", 0).execute()
    ensure_defaults(client)


def main() -> int:
    load_dotenv()
    args = parse_args()
    if not args.yes and input(
        "This deletes posts, books, author profile, categories, and images. "
        "Type RESET to continue: "
    ).strip() != "RESET":
        raise ValueError("Reset cancelled.")

    url = os.getenv("SUPABASE_URL", "").strip()
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not service_key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before resetting content.")

    client = create_client(url, service_key)
    print(f"Resetting content in Supabase project {urlparse(url).hostname or 'unknown host'} ...")
    reset_content(client)
    print("Content reset to defaults; admin accounts, messages, sessions, tags, and rate limits were retained.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Content reset failed: {error}", file=sys.stderr)
        raise SystemExit(1)
