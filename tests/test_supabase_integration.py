from __future__ import annotations

import os
from urllib.parse import urlparse
from uuid import uuid4

import pytest

from app import create_app


@pytest.mark.integration
def test_local_supabase_routes_and_private_storage():
    if os.getenv("RUN_SUPABASE_INTEGRATION") != "1":
        pytest.skip("Set RUN_SUPABASE_INTEGRATION=1 to run local Supabase tests.")

    url = os.getenv("SUPABASE_TEST_URL", "http://127.0.0.1:54321")
    if urlparse(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail("Integration tests are restricted to a local Supabase instance.")

    service_key = os.getenv("SUPABASE_TEST_SERVICE_ROLE_KEY", "").strip()
    if not service_key:
        pytest.fail("Set SUPABASE_TEST_SERVICE_ROLE_KEY for the local Supabase instance.")

    from supabase import create_client

    client = create_client(url, service_key)
    app = create_app(
        {
            "TESTING": True,
            "IP_HASH_SECRET": "local-supabase-integration-test",
            "COOKIE_SECURE": False,
            "ALLOWED_ORIGINS": [],
            "SUPABASE_CLIENT": client,
            "SUPABASE_STORAGE_BUCKET": "site-images",
        }
    )
    categories = app.test_client().get("/api/categories")
    assert categories.status_code == 200
    assert {item["slug"] for item in categories.json["items"]} >= {
        "wits",
        "book-notes",
    }

    bucket = client.storage.from_("site-images")
    path = f".integration/{uuid4().hex}.png"
    image = b"\x89PNG\r\n\x1a\n"
    uploaded = False
    try:
        bucket.upload(
            path,
            image,
            file_options={"content-type": "image/png", "upsert": "false"},
        )
        uploaded = True
        assert bucket.download(path) == image
    finally:
        if uploaded:
            bucket.remove([path])
