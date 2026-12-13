from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import create_app
from app.security import hash_token
from app.services.auth import hash_password


class FakeResponse:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count

    def execute(self):
        return self


def _split_fields(value: str) -> list[str]:
    fields = []
    start = depth = 0
    for index, char in enumerate(value):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            fields.append(value[start:index].strip())
            start = index + 1
    fields.append(value[start:].strip())
    return [field for field in fields if field]


class FakeQuery:
    def __init__(self, client, table):
        self.client = client
        self.table_name = table
        self.operation = "select"
        self.columns = "*"
        self.filters = []
        self.orders = []
        self.start = None
        self.stop = None
        self.payload = None
        self.conflict = None
        self.ignore_duplicates = False
        self.returning = False
        self.head = False
        self.or_filter = None

    def select(self, columns="*", count=None, head=False, **_kwargs):
        self.columns = columns
        self.returning = self.operation != "select"
        self.head = head
        return self

    def insert(self, payload, **_kwargs):
        self.operation = "insert"
        self.returning = True
        self.payload = payload
        return self

    def update(self, payload, **_kwargs):
        self.operation = "update"
        self.returning = True
        self.payload = payload
        return self

    def delete(self, **_kwargs):
        self.operation = "delete"
        self.returning = True
        return self

    def upsert(self, payload, on_conflict=None, ignore_duplicates=False, **_kwargs):
        self.operation = "upsert"
        self.returning = True
        self.payload = payload
        self.conflict = on_conflict or "id"
        self.ignore_duplicates = ignore_duplicates
        return self

    def eq(self, key, value):
        self.filters.append(("eq", key, value))
        return self

    def neq(self, key, value):
        self.filters.append(("neq", key, value))
        return self

    def gt(self, key, value):
        self.filters.append(("gt", key, value))
        return self

    def lt(self, key, value):
        self.filters.append(("lt", key, value))
        return self

    def in_(self, key, values):
        self.filters.append(("in", key, list(values)))
        return self

    def or_(self, expression, **_kwargs):
        self.or_filter = expression
        return self

    def order(self, key, desc=False, nullsfirst=None, **_kwargs):
        self.orders.append((key, desc, nullsfirst))
        return self

    def limit(self, count):
        self.stop = count
        self.start = 0
        return self

    def range(self, start, end):
        self.start = start
        self.stop = end + 1
        return self

    def _value(self, row, key):
        if "." not in key:
            return row.get(key)
        relation, field = key.split(".", 1)
        if relation == "posts":
            related = next(
                (item for item in self.client.tables["posts"] if item["id"] == row["post_id"]),
                {},
            )
            return related.get(field)
        return row.get(relation, {}).get(field)

    def _matches_or(self, row):
        if not self.or_filter:
            return True
        search_terms = re.findall(r'([\w.]+)\.ilike\."%?(.*?)%?"', self.or_filter)
        if search_terms:
            return any(
                str(self._value(row, field) or "").lower().find(term.replace("\\_", "_").replace("\\%", "%").lower()) >= 0
                for field, term in search_terms
            )
        pair = re.search(
            r"(\w+)\.(gt|lt)\.([^,]+),and\((\w+)\.eq\.([^,]+),(\w+)\.(gt|lt)\.([^)]+)\)",
            self.or_filter,
        )
        if pair:
            field_a, op_a, value_a, field_b, value_b, field_c, op_c, value_c = pair.groups()
            first = self._value(row, field_a)
            second = self._value(row, field_b)
            third = self._value(row, field_c)
            compare_a = first is not None and (
                first > value_a if op_a == "gt" else first < value_a
            )
            compare_c = third is not None and (
                third > int(value_c) if op_c == "gt" else third < int(value_c)
            )
            return compare_a or (str(second) == value_b and compare_c)
        return True

    def _matches(self, row):
        for operation, key, expected in self.filters:
            value = self._value(row, key)
            if operation == "eq" and value != expected:
                return False
            if operation == "neq" and value == expected:
                return False
            if operation == "in" and value not in expected:
                return False
            if operation == "gt" and (value is None or value <= expected):
                return False
            if operation == "lt" and (value is None or value >= expected):
                return False
        return self._matches_or(row)

    def _related(self, row, relation):
        if self.table_name == "sessions" and relation.startswith("admins"):
            return next(
                (admin for admin in self.client.tables["admins"] if admin["id"] == row["admin_id"]),
                None,
            )
        if self.table_name == "post_tags" and relation.startswith("tags"):
            return next(
                (tag for tag in self.client.tables["tags"] if tag["id"] == row["tag_id"]),
                None,
            )
        if self.table_name == "post_tags" and relation.startswith("posts"):
            return next(
                (post for post in self.client.tables["posts"] if post["id"] == row["post_id"]),
                None,
            )
        return None

    def _project(self, row):
        if self.columns == "*":
            return copy.deepcopy(row)
        output = {}
        for field in _split_fields(self.columns):
            if "(" in field:
                relation = field.split("(", 1)[0]
                relation_row = self._related(row, relation)
                if relation_row is not None:
                    nested = field[field.index("(") + 1 : -1]
                    output[relation.split("!")[0]] = {
                        key: relation_row.get(key)
                        for key in _split_fields(nested)
                    }
            else:
                output[field] = row.get(field)
        return output

    def execute(self):
        records = self.client.tables.setdefault(self.table_name, [])
        if self.operation in {"insert", "upsert"}:
            incoming = self.payload if isinstance(self.payload, list) else [self.payload]
            output = []
            for item in incoming:
                record = copy.deepcopy(item)
                if self.operation == "upsert":
                    conflict_fields = self.conflict.split(",")
                    existing = next(
                        (
                            row
                            for row in records
                            if all(row.get(field) == record.get(field) for field in conflict_fields)
                        ),
                        None,
                    )
                    if existing:
                        if not self.ignore_duplicates:
                            existing.update(record)
                        output.append(existing)
                        continue
                if "id" not in record and self.table_name != "post_tags":
                    record["id"] = max((row.get("id", 0) for row in records), default=0) + 1
                record.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                record.setdefault("updated_at", datetime.now(timezone.utc).isoformat())
                if self.table_name == "messages":
                    record.setdefault("is_read", False)
                    record.setdefault("read_at", None)
                records.append(record)
                output.append(record)
            return FakeResponse([self._project(row) for row in output] if self.returning else [])

        selected = [row for row in records if self._matches(row)]
        if self.operation == "update":
            for row in selected:
                row.update(self.payload)
            output = selected
        elif self.operation == "delete":
            removed = set(id(row) for row in selected)
            self.client.tables[self.table_name] = [
                row for row in records if id(row) not in removed
            ]
            output = selected
        else:
            output = selected

        for key, desc, nullsfirst in reversed(self.orders):
            output.sort(
                key=lambda row: (
                    self._value(row, key) is None,
                    self._value(row, key),
                ),
                reverse=bool(desc and nullsfirst is not False),
            )
            if desc and nullsfirst is False:
                output.sort(
                    key=lambda row: self._value(row, key) is not None,
                    reverse=True,
                )
                output.sort(
                    key=lambda row: self._value(row, key) or "",
                    reverse=True,
                )
        count = len(output)
        start = self.start or 0
        end = self.stop if self.stop is not None else count
        output = output[start:end]
        projected = [self._project(row) for row in output]
        return FakeResponse([] if self.head else projected, count)


class FakeStorageBucket:
    def __init__(self, storage, bucket_name):
        self.storage = storage
        self.bucket_name = bucket_name

    def upload(self, path, data, file_options=None):
        self.storage.files[(self.bucket_name, path)] = bytes(data)
        return {"path": path}

    def download(self, path):
        return self.storage.files[(self.bucket_name, path)]

    def remove(self, paths):
        for path in paths:
            self.storage.files.pop((self.bucket_name, path), None)


class FakeStorage:
    def __init__(self):
        self.files = {}

    def from_(self, bucket_name):
        return FakeStorageBucket(self, bucket_name)


class FakeDatabaseClient:
    def __init__(self):
        self.tables = {
            "admins": [
                {
                    "id": 1,
                    "username": "admin",
                    "password_hash": hash_password("very-secure-password"),
                    "failed_attempts": 0,
                    "locked_until": None,
                    "last_login_at": None,
                }
            ],
            "sessions": [],
            "images": [],
            "categories": [
                {
                    "id": 1,
                    "slug": "wits",
                    "name": "Wits",
                    "description": "Short, clever pieces that play with ideas and language.",
                    "sort_order": 1,
                },
                {
                    "id": 2,
                    "slug": "book-notes",
                    "name": "Book Notes",
                    "description": "Notes from inside a work in progress.",
                    "sort_order": 2,
                },
            ],
            "posts": [],
            "tags": [],
            "post_tags": [],
            "books": [
                {
                    "id": 1,
                    "title": "The Book",
                    "subtitle": "A work in progress",
                    "introduction": "",
                    "synopsis": "",
                    "progress_percent": 42,
                    "progress_note": "First draft",
                    "status": "drafting",
                    "release_date": None,
                    "cover_image_id": None,
                }
            ],
            "author_profile": [
                {
                    "id": 1,
                    "name": "Mohith",
                    "pen_name": "Dhira",
                    "tagline": "A jack of all trades, master of none.",
                    "introduction": "",
                    "biography": "",
                    "writing_interests": "",
                    "personal_description": "",
                    "profile_image_id": None,
                    "public_email": None,
                    "location": "",
                    "social_links": {},
                }
            ],
            "messages": [],
            "rate_limit_buckets": [],
        }
        self.storage = FakeStorage()

    def table(self, name):
        return FakeQuery(self, name)

    def rpc(self, name, params=None):
        params = params or {}
        if name == "consume_rate_limit":
            return FakeResponse(True)
        if name == "sync_post_tags":
            self.tables["post_tags"] = [
                row for row in self.tables["post_tags"] if row["post_id"] != params["p_post_id"]
            ]
            for item in params["p_names"]:
                tag = next(
                    (row for row in self.tables["tags"] if row["slug"] == item["slug"]),
                    None,
                )
                if not tag:
                    tag = {
                        "id": max((row["id"] for row in self.tables["tags"]), default=0) + 1,
                        **item,
                    }
                    self.tables["tags"].append(tag)
                self.tables["post_tags"].append(
                    {"post_id": params["p_post_id"], "tag_id": tag["id"]}
                )
            return FakeResponse(None)
        if name == "admin_dashboard_counts":
            posts = self.tables["posts"]
            messages = self.tables["messages"]
            return FakeResponse(
                {
                    "published_posts": sum(row["status"] == "published" for row in posts),
                    "draft_posts": sum(row["status"] == "draft" for row in posts),
                    "published_poems": sum(
                        row["status"] == "published" and row["type"] == "poem"
                        for row in posts
                    ),
                    "published_articles": sum(
                        row["status"] == "published" and row["type"] == "article"
                        for row in posts
                    ),
                    "books_total": len(self.tables["books"]),
                    "messages_total": len(messages),
                    "messages_unread": sum(not row["is_read"] for row in messages),
                }
            )
        if name == "sync_identity_sequences":
            return FakeResponse(None)
        raise AssertionError(f"Unexpected RPC: {name}")


@pytest.fixture
def fake_database():
    return FakeDatabaseClient()


@pytest.fixture
def app(fake_database):
    return create_app(
        {
            "TESTING": True,
            "IP_HASH_SECRET": "test-ip-secret",
            "ALLOWED_ORIGINS": ["https://frontend.example"],
            "COOKIE_SECURE": False,
            "DATABASE_CLIENT": fake_database,
            "MAX_UPLOAD_MB": 8,
            "STORAGE_BUCKET": "site-images",
        }
    )


@pytest.fixture
def client(app, fake_database):
    test_client = app.test_client()
    session_token = "admin-session-token-that-is-long-enough"
    fake_database.tables["sessions"].append(
        {
            "id": 1,
            "token_hash": hash_token(session_token),
            "admin_id": 1,
            "expires_at": "2099-01-01T00:00:00+00:00",
        }
    )
    test_client.set_cookie("dhira_sid", session_token)
    test_client.get("/api/csrf")
    return test_client
