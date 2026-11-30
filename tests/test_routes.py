from __future__ import annotations

import base64
import io

from app.services.auth import verify_password
from scripts.reset_content import reset_content


def api_json(client, method, path, *, json=None, data=None, headers=None):
    csrf = client.get("/api/csrf").headers["X-CSRF-Token"]
    request_headers = {"X-CSRF-Token": csrf}
    request_headers.update(headers or {})
    return client.open(
        path,
        method=method,
        json=json,
        data=data,
        headers=request_headers,
    )


def test_health_csrf_migrate_and_api_not_found(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"

    csrf = client.get("/api/csrf")
    assert len(csrf.json["csrfToken"]) >= 40

    assert client.get("/api/migrate").status_code == 404
    migrated = client.get("/api/migrate?token=test-migrate-token&unlock=1")
    assert migrated.status_code == 200
    assert migrated.json["ok"] is True
    assert migrated.json["unlocked"] is True
    assert migrated.json["seeded"] is True
    assert client.get("/api/not-a-route").json == {"error": "API route not found."}


def test_password_verification_matches_existing_node_scrypt_hashes():
    node_hash = (
        "scrypt$16384$8$1$c2FsdC1mb3Itbm9kZS10ZXN0$"
        "Mu0EW7d8Sbr6HoV3M1IHQBLtO8FUTIWJSHdMhHQYJt9KQcpf8OG4JpuHg35jEl1i"
        "ZE1MH8Oi4UMJfXlJJoLhpQ"
    )
    assert verify_password("compatibility-test-password", node_hash)
    assert not verify_password("incorrect-password", node_hash)


def test_csrf_mismatch_returns_the_existing_error(client):
    response = client.post(
        "/api/contact",
        json={},
        headers={"X-CSRF-Token": "a" * 43},
    )
    assert response.status_code == 403
    assert response.json["error"] == (
        "Your security token is invalid. Refresh the page and try again."
    )


def test_public_routes_and_post_search_detail(client, fake_supabase):
    assert client.get("/api/categories").status_code == 200
    assert len(client.get("/api/categories").json["items"]) == 2
    assert client.get("/api/tags").json["items"] == []
    assert client.get("/api/books").json["items"][0]["title"] == "The Book"
    assert client.get("/api/books/1").json["book"]["id"] == 1
    assert client.get("/api/author").json["author"]["pen_name"] == "Dhira"
    assert client.get("/api/books/not-a-number").status_code == 404

    payload = {
        "title": "Lamp poem",
        "content": "The lamp is low,\nand the house is quiet.\n\nI keep one word like coal.",
        "type": "poem",
        "status": "published",
        "featured": True,
        "tags": ["stillness", "morning"],
    }
    created = api_json(client, "POST", "/api/admin/posts", json=payload)
    assert created.status_code == 201
    post = created.json["post"]
    assert post["category"]["slug"] == "wits"
    assert post["content"] == payload["content"]
    assert post["reading_minutes"] == 1
    assert len(post["tags"]) == 2

    listing = client.get("/api/posts?category=wits&q=coal&per_page=50")
    assert listing.status_code == 200
    assert listing.json["items"][0]["id"] == post["id"]
    assert "content" not in listing.json["items"][0]
    detail = client.get(f"/api/posts/{post['slug']}")
    assert detail.json["post"]["content"] == payload["content"]
    assert detail.json["newer"] is None
    assert detail.json["older"] is None
    assert client.get("/api/tags").json["items"][0]["post_count"] == 1


def test_admin_post_operations(client):
    created = api_json(
        client,
        "POST",
        "/api/admin/posts",
        json={"title": "Draft note", "content": "A first draft body.", "tags": []},
    )
    assert created.status_code == 201
    post = created.json["post"]
    assert post["status"] == "draft"

    assert client.get("/api/admin/posts?status=draft").json["items"][0]["id"] == post["id"]
    assert client.get(f"/api/admin/posts/{post['id']}").json["post"]["content"] == "A first draft body."
    assert client.get("/api/admin/stats").json["stats"]["draft_posts"] == 1

    duplicated = api_json(
        client, "POST", f"/api/admin/posts/{post['id']}/duplicate", json={}
    )
    assert duplicated.status_code == 201
    assert duplicated.json["post"]["status"] == "draft"
    assert duplicated.json["post"]["slug"] != post["slug"]

    status = api_json(
        client,
        "PATCH",
        f"/api/admin/posts/{post['id']}/status",
        json={"status": "published"},
    )
    assert status.json["post"]["status"] == "published"
    update = api_json(
        client,
        "PUT",
        f"/api/admin/posts/{post['id']}",
        json={
            "title": "Draft note changed",
            "content": "A changed body.",
            "status": "published",
            "footer_note": "A closing note",
            "tags": ["changed"],
        },
    )
    assert update.status_code == 200
    assert update.json["post"]["footer_note"] == "A closing note"

    deleted = api_json(client, "DELETE", f"/api/admin/posts/{post['id']}")
    assert deleted.json["id"] == post["id"]
    assert client.get(f"/api/posts/{post['slug']}").status_code == 404


def test_validation_handles_numeric_ids_and_non_scalar_enums(client):
    valid_id = api_json(
        client,
        "POST",
        "/api/admin/posts",
        json={
            "title": "Linked post",
            "content": "A valid body.",
            "category_id": 1.0,
            "tags": [],
        },
    )
    assert valid_id.status_code == 201
    assert valid_id.json["post"]["category"]["id"] == 1

    invalid_enum = api_json(
        client,
        "POST",
        "/api/admin/posts",
        json={"title": "Invalid post", "content": "A valid body.", "type": []},
    )
    assert invalid_enum.status_code == 400
    assert invalid_enum.json["fields"]["type"] == "Invalid enum value."


def test_duplicate_post_title_gets_unique_slug(client):
    payload = {"title": "Repeated title", "content": "A first body.", "tags": []}
    first = api_json(client, "POST", "/api/admin/posts", json=payload)
    second = api_json(
        client,
        "POST",
        "/api/admin/posts",
        json={**payload, "content": "A second body."},
    )
    assert first.status_code == second.status_code == 201
    assert second.json["post"]["slug"] != first.json["post"]["slug"]


def test_category_and_tag_admin_routes(client):
    created = api_json(
        client,
        "POST",
        "/api/admin/categories",
        json={"name": "Essays", "description": "Long pieces"},
    )
    assert created.status_code == 201
    category_id = created.json["category"]["id"]
    updated = api_json(
        client,
        "PUT",
        f"/api/admin/categories/{category_id}",
        json={"name": "Essays revised", "description": "", "slug": "essays"},
    )
    assert updated.json["category"]["slug"] == "essays"
    assert client.get("/api/admin/categories").status_code == 200
    assert client.get("/api/admin/categories/tags/all").status_code == 200
    deleted = api_json(client, "DELETE", f"/api/admin/categories/{category_id}")
    assert deleted.json["id"] == category_id
    assert api_json(client, "DELETE", "/api/admin/categories/tags/500").status_code == 404


def test_books_and_author_admin_routes(client):
    created = api_json(
        client,
        "POST",
        "/api/admin/books",
        json={
            "title": "Second Book",
            "progress_percent": 42,
            "status": "drafting",
            "release_date": "2027-03-01",
        },
    )
    assert created.status_code == 201
    book_id = created.json["book"]["id"]
    assert client.get("/api/admin/books?per_page=100").status_code == 200
    assert client.get(f"/api/admin/books/{book_id}").status_code == 200
    updated = api_json(
        client,
        "PUT",
        f"/api/admin/books/{book_id}",
        json={
            "title": "Second Book",
            "progress_percent": 63,
            "status": "editing",
            "release_date": "2027-03-01",
        },
    )
    assert updated.json["book"]["progress_percent"] == 63
    assert api_json(client, "DELETE", f"/api/admin/books/{book_id}").status_code == 200

    author = api_json(
        client,
        "PUT",
        "/api/admin/author",
        json={
            "name": "Mohith",
            "pen_name": "Dhira",
            "public_email": "hello@example.com",
            "social_links": {"website": "https://example.com", "instagram": ""},
        },
    )
    assert author.json["author"]["social_links"] == {"website": "https://example.com"}
    assert client.get("/api/admin/author").json["author"]["public_email"] == "hello@example.com"


def test_contact_and_admin_message_lifecycle(client):
    result = api_json(
        client,
        "POST",
        "/api/contact",
        json={
            "name": "Reader",
            "email": "reader@example.com",
            "subject": "Hello there",
            "message": "I enjoyed reading your recent poem.",
            "category": "reader",
            "website": "",
        },
    )
    assert result.status_code == 201
    assert api_json(
        client,
        "POST",
        "/api/contact",
        json={
            "name": "Reader",
            "email": "reader@example.com",
            "subject": "Hello there",
            "message": "I enjoyed reading your recent poem.",
            "category": "reader",
            "website": "",
        },
    ).json["message"].startswith("Thank you —")
    assert api_json(
        client,
        "POST",
        "/api/contact",
        json={
            "name": "Spam",
            "email": "spam@example.com",
            "subject": "Spam",
            "message": "This is a spam message.",
            "website": "https://spam.example",
        },
    ).status_code == 400

    listing = client.get("/api/admin/messages?status=unread&per_page=50")
    assert listing.status_code == 200
    message = listing.json["items"][0]
    assert message["message_length"] == len("I enjoyed reading your recent poem.")
    opened = client.get(f"/api/admin/messages/{message['id']}")
    assert opened.json["message"]["is_read"] is True
    unread = api_json(
        client,
        "PATCH",
        f"/api/admin/messages/{message['id']}",
        json={"is_read": False},
    )
    assert unread.json["message"]["is_read"] is False
    assert api_json(
        client, "DELETE", f"/api/admin/messages/{message['id']}"
    ).status_code == 200


def test_upload_validation_image_serving_and_delete(client, fake_supabase):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    uploaded = api_json(
        client,
        "POST",
        "/api/admin/uploads",
        data={"image": (io.BytesIO(png), "pixel.png", "image/png")},
    )
    assert uploaded.status_code == 201
    image = uploaded.json["image"]
    served = client.get(image["url"])
    assert served.status_code == 200
    assert served.data == png
    assert served.headers["Content-Type"].startswith("image/png")
    assert client.get(image["url"], headers={"If-None-Match": served.headers["ETag"]}).status_code == 304

    invalid = api_json(
        client,
        "POST",
        "/api/admin/uploads",
        data={"image": (io.BytesIO(b"not an image"), "fake.png", "image/png")},
    )
    assert invalid.status_code == 400
    oversized = api_json(
        client,
        "POST",
        "/api/admin/uploads",
        data={
            "image": (
                io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * (8 * 1024 * 1024)),
                "oversized.png",
                "image/png",
            )
        },
    )
    assert oversized.status_code == 413
    removed = api_json(client, "DELETE", f"/api/admin/uploads/{image['id']}")
    assert removed.status_code == 200
    assert client.get(image["url"]).status_code == 404


def test_auth_csrf_and_protected_routes(app, fake_supabase, monkeypatch):
    unauthenticated = app.test_client()
    unauthenticated.get("/api/csrf")
    assert unauthenticated.get("/api/admin/stats").status_code == 401
    csrf = unauthenticated.get("/api/csrf").headers["X-CSRF-Token"]
    assert unauthenticated.post(
        "/api/auth/login",
        json={"username": "admin", "password": "very-secure-password"},
    ).status_code == 403

    login = unauthenticated.post(
        "/api/auth/login",
        json={"username": "admin", "password": "very-secure-password"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200
    assert login.json["admin"]["username"] == "admin"
    assert unauthenticated.get("/api/auth/me").status_code == 200
    changed = api_json(
        unauthenticated,
        "POST",
        "/api/auth/password",
        json={
            "current_password": "very-secure-password",
            "new_password": "another-secure-password",
        },
    )
    assert changed.status_code == 200
    assert api_json(unauthenticated, "POST", "/api/auth/logout", json={}).status_code == 200
    assert unauthenticated.get("/api/auth/me").status_code == 401


def test_validation_origin_and_cron(app, monkeypatch):
    client = app.test_client()
    client.get("/api/csrf")
    invalid = api_json(
        client,
        "POST",
        "/api/contact",
        json={"name": "x", "email": "not-an-email", "subject": "Hi", "message": "short"},
    )
    assert invalid.status_code == 400
    assert "email" in invalid.json["fields"]

    bad_origin = api_json(
        client,
        "POST",
        "/api/contact",
        json={
            "name": "Reader",
            "email": "reader@example.com",
            "subject": "Hello there",
            "message": "This message is long enough.",
        },
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    assert client.get("/api/cron/cleanup-sessions").status_code == 401
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    cleaned = client.get(
        "/api/cron/cleanup-sessions",
        headers={"Authorization": "Bearer test-cron-secret"},
    )
    assert cleaned.status_code == 200
    assert cleaned.json["ok"] is True


def test_login_lockout_after_five_invalid_passwords(app):
    client = app.test_client()
    responses = [
        api_json(
            client,
            "POST",
            "/api/auth/login",
            json={"username": "admin", "password": "incorrect-password"},
        )
        for _ in range(5)
    ]
    assert [response.status_code for response in responses] == [401, 401, 401, 401, 429]


def test_author_rejects_javascript_social_links(client):
    response = api_json(
        client,
        "PUT",
        "/api/admin/author",
        json={
            "name": "Mohith",
            "social_links": {"website": "javascript:alert(1)"},
        },
    )
    assert response.status_code == 400


def test_content_reset_restores_defaults_and_keeps_operational_data(
    fake_supabase, monkeypatch
):
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "site-images")
    fake_supabase.tables["posts"].append({"id": 7, "status": "draft", "type": "article"})
    fake_supabase.tables["post_tags"].append({"post_id": 7, "tag_id": 3})
    fake_supabase.tables["tags"].append({"id": 3, "name": "kept", "slug": "kept"})
    fake_supabase.tables["categories"].append(
        {"id": 3, "name": "Temporary", "slug": "temporary", "sort_order": 3}
    )
    fake_supabase.tables["books"].append({"id": 2, "title": "Temporary"})
    fake_supabase.tables["author_profile"][0]["name"] = "Temporary"
    fake_supabase.tables["images"].append(
        {
            "id": 1,
            "storage_path": "images/1/temporary.png",
            "filename": "temporary.png",
        }
    )
    fake_supabase.storage.files[("site-images", "images/1/temporary.png")] = b"image"
    fake_supabase.tables["sessions"].append({"id": 10, "admin_id": 1})
    fake_supabase.tables["messages"].append(
        {
            "id": 10,
            "name": "Reader",
            "email": "reader@example.com",
            "subject": "Hello",
            "message": "A message.",
        }
    )

    reset_content(fake_supabase)

    assert fake_supabase.tables["posts"] == []
    assert fake_supabase.tables["post_tags"] == []
    assert [row["slug"] for row in fake_supabase.tables["categories"]] == [
        "wits",
        "book-notes",
    ]
    assert len(fake_supabase.tables["books"]) == 1
    assert fake_supabase.tables["author_profile"][0]["name"] == "Mohith"
    assert fake_supabase.tables["images"] == []
    assert fake_supabase.storage.files == {}
    assert fake_supabase.tables["tags"][0]["slug"] == "kept"
    assert fake_supabase.tables["admins"]
    assert fake_supabase.tables["sessions"][0]["id"] == 10
    assert fake_supabase.tables["messages"][0]["id"] == 10
