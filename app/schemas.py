from __future__ import annotations

import math
import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from app.exceptions import ValidationError


def strip_controls(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(
        char for char in value
        if char in "\n\t" or ord(char) >= 32 and ord(char) != 127
    )


def one_line(value: str) -> str:
    return " ".join(strip_controls(value).split()).strip()


def multi_line(value: str) -> str:
    return re.sub(r"[ \t]+$", "", strip_controls(value), flags=re.MULTILINE).strip()


class Fields:
    def __init__(self, value: Any):
        self.errors: dict[str, str] = {}
        self.data = value if isinstance(value, dict) else {}
        if not isinstance(value, dict):
            self.errors["_"] = "Expected an object."

    def fail(self, key: str, message: str) -> None:
        self.errors.setdefault(key, message)

    def finish(self, result: dict[str, Any]) -> dict[str, Any]:
        if self.errors:
            raise ValidationError(next(iter(self.errors.values())), self.errors)
        return result

    def short(
        self, key: str, label: str, minimum: int, maximum: int, optional: bool = False
    ) -> str:
        value = self.data.get(key)
        if optional and value is None:
            value = ""
        if value is None and not optional:
            self.fail(key, f"{label} is required.")
            return ""
        if not isinstance(value, str):
            self.fail(key, f"{label} is required.")
            return ""
        value = one_line(value)
        if len(value) < minimum:
            self.fail(key, f"{label} is too short.")
        if len(value) > maximum:
            self.fail(key, f"{label} cannot exceed {maximum} characters.")
        return value

    def long(self, key: str, label: str, minimum: int, maximum: int, optional=False) -> str:
        value = self.data.get(key)
        if optional and value is None:
            value = ""
        if value is None and not optional:
            self.fail(key, f"{label} is required.")
            return ""
        if not isinstance(value, str):
            self.fail(key, f"{label} is required.")
            return ""
        value = multi_line(value)
        if len(value) < minimum:
            self.fail(key, f"{label} is too short.")
        if len(value) > maximum:
            self.fail(key, f"{label} cannot exceed {maximum:,} characters.")
        return value

    def slug(self, key: str = "slug") -> str:
        value = self.data.get(key)
        if value is None:
            value = ""
        if not isinstance(value, str):
            self.fail(key, "Use lowercase letters, numbers and hyphens only.")
            return ""
        value = one_line(value)
        if len(value) > 90:
            self.fail(key, "Slug cannot exceed 90 characters.")
        if not re.fullmatch(r"(?:[a-z0-9]+(?:-[a-z0-9]+)*)?", value):
            self.fail(key, "Use lowercase letters, numbers and hyphens only.")
        return value

    def optional_id(self, key: str) -> int | None:
        value = self.data.get(key)
        if value in ("", None):
            return None
        try:
            number_value = float(value)
        except (TypeError, ValueError, OverflowError):
            number_value = 0
        if not math.isfinite(number_value) or not number_value.is_integer():
            self.fail(key, "Choose a valid item.")
            return None
        number = int(number_value)
        if number <= 0:
            self.fail(key, "Choose a valid item.")
            return None
        return number

    def optional_date(self, key: str) -> str | None:
        value = self.data.get(key)
        if value in ("", None):
            return None
        if not isinstance(value, str):
            self.fail(key, "Use a real date in the format YYYY-MM-DD.")
            return None
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError
        except ValueError:
            self.fail(key, "Use a real date in the format YYYY-MM-DD.")
            return None
        return value


def parse_login(body: Any) -> dict[str, Any]:
    f = Fields(body)
    username = f.short("username", "Username", 1, 100)
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(password, str) or not 1 <= len(password) <= 200:
        f.fail("password", "Password is required.")
    return f.finish({"username": username, "password": password or ""})


def parse_password_change(body: Any) -> dict[str, str]:
    f = Fields(body)
    current = body.get("current_password") if isinstance(body, dict) else None
    new = body.get("new_password") if isinstance(body, dict) else None
    if not isinstance(current, str) or not current or len(current) > 200:
        f.fail("current_password", "Enter your current password.")
    if not isinstance(new, str) or len(new) < 10:
        f.fail("new_password", "Use at least 10 characters.")
    elif len(new) > 200:
        f.fail("new_password", "Password is too long.")
    return f.finish({"current_password": current or "", "new_password": new or ""})


def _flag(value: Any) -> bool:
    return value is True or value == "true" or value == 1 or value == "1"


def _tag_list(f: Fields) -> list[str]:
    value = f.data.get("tags")
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        value = str(value).split(",")
    tags: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            f.fail("tags", "Expected an array of text tags.")
            return []
        name = one_line(str(raw))[:40]
        folded = name.lower()
        if name and folded not in seen:
            seen.add(folded)
            tags.append(name)
    return tags[:12]


def parse_post(body: Any) -> dict[str, Any]:
    f = Fields(body)
    result: dict[str, Any] = {
        "title": f.short("title", "Title", 1, 300),
        "subtitle": f.short("subtitle", "", 0, 300, True),
        "content": f.long("content", "Content", 1, 200_000),
        "footer_note": f.long("footer_note", "", 0, 20_000, True),
        "excerpt": f.short("excerpt", "", 0, 500, True),
        "category_id": f.optional_id("category_id"),
        "cover_image_id": f.optional_id("cover_image_id"),
        "published_on": f.optional_date("published_on"),
        "slug": f.slug(),
        "tags": _tag_list(f),
    }
    post_type = f.data.get("type", "article")
    status = f.data.get("status", "draft")
    if post_type not in ("poem", "article"):
        f.fail("type", "Invalid enum value.")
    if status not in ("draft", "published"):
        f.fail("status", "Invalid enum value.")
    result["type"] = post_type if post_type in ("poem", "article") else "article"
    result["status"] = status if status in ("draft", "published") else "draft"
    result["featured"] = _flag(f.data.get("featured", False))
    return f.finish(result)


def parse_post_status(body: Any) -> dict[str, str]:
    f = Fields(body)
    status = f.data.get("status")
    if status not in ("draft", "published"):
        f.fail("status", "Invalid enum value.")
    return f.finish({"status": status})


def parse_category(body: Any) -> dict[str, Any]:
    f = Fields(body)
    result = {
        "name": f.short("name", "Category name", 1, 80),
        "description": f.short("description", "", 0, 300, True),
        "slug": f.slug(),
    }
    return f.finish(result)


def parse_book(body: Any) -> dict[str, Any]:
    f = Fields(body)
    result = {
        "title": f.short("title", "Book title", 1, 200),
        "subtitle": f.short("subtitle", "", 0, 300, True),
        "introduction": f.long("introduction", "", 0, 4_000, True),
        "synopsis": f.long("synopsis", "", 0, 12_000, True),
        "progress_note": f.short("progress_note", "", 0, 120, True),
        "release_date": f.optional_date("release_date"),
        "cover_image_id": f.optional_id("cover_image_id"),
    }
    raw_progress = f.data.get("progress_percent", 0)
    if raw_progress is None:
        raw_progress = 0
    try:
        progress = float(raw_progress)
        if not progress.is_integer():
            raise ValueError
        progress = int(progress)
    except (TypeError, ValueError):
        progress = 0
        f.fail("progress_percent", "Progress must be a number.")
    if not 0 <= progress <= 100:
        f.fail(
            "progress_percent",
            "Progress cannot be below 0." if progress < 0 else "Progress cannot be above 100.",
        )
    result["progress_percent"] = progress
    status = f.data.get("status", "drafting")
    statuses = {"drafting", "editing", "with_editor", "cover_design", "preorder", "published"}
    if status not in tuple(statuses):
        f.fail("status", "Invalid enum value.")
    result["status"] = status if status in statuses else "drafting"
    return f.finish(result)


def _http_url(f: Fields, key: str, value: Any) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        f.fail(f"social_links.{key}", "Enter a full link starting with http:// or https://")
        return ""
    value = one_line(value)
    if len(value) > 500:
        f.fail(f"social_links.{key}", "Link is too long.")
    if value:
        try:
            parsed = urlsplit(value)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError
        except ValueError:
            f.fail(f"social_links.{key}", "Enter a full link starting with http:// or https://")
    return value


def parse_author(body: Any) -> dict[str, Any]:
    f = Fields(body)
    result: dict[str, Any] = {
        "name": f.short("name", "Name", 1, 120),
        "pen_name": f.short("pen_name", "", 0, 120, True),
        "tagline": f.short("tagline", "", 0, 240, True),
        "introduction": f.long("introduction", "", 0, 4_000, True),
        "biography": f.long("biography", "", 0, 12_000, True),
        "writing_interests": f.short("writing_interests", "", 0, 500, True),
        "personal_description": f.long("personal_description", "", 0, 8_000, True),
        "profile_image_id": f.optional_id("profile_image_id"),
        "location": f.short("location", "", 0, 120, True),
    }
    email = f.data.get("public_email")
    if email is None or isinstance(email, str) and not email.strip():
        result["public_email"] = None
    elif not isinstance(email, str) or len(email.strip()) > 200 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()
    ):
        f.fail("public_email", "Enter a valid email address.")
        result["public_email"] = None
    else:
        result["public_email"] = email.strip()
    links = f.data.get("social_links", {})
    if not isinstance(links, dict):
        f.fail("social_links", "Expected an object.")
        links = {}
    allowed = (
        "website",
        "instagram",
        "x",
        "facebook",
        "goodreads",
        "linkedin",
        "youtube",
        "newsletter",
    )
    result["social_links"] = {
        key: _http_url(f, key, links[key])
        for key in allowed
        if key in links
    }
    return f.finish(result)


def parse_contact(body: Any) -> dict[str, Any]:
    f = Fields(body)
    result = {
        "name": f.short("name", "Name", 2, 100),
        "subject": f.short("subject", "Subject", 3, 200),
        "message": f.long("message", "Message", 10, 5_000),
    }
    email = f.data.get("email")
    email = email.strip().lower() if isinstance(email, str) else ""
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
        f.fail("email", "Enter a valid email address.")
    result["email"] = email
    category = f.data.get("category", "general")
    if category not in ("general", "reader", "book", "poetry", "other"):
        f.fail("category", "Invalid enum value.")
    result["category"] = category if category in {
        "general", "reader", "book", "poetry", "other"
    } else "general"
    return f.finish(result)


def parse_message_update(body: Any) -> dict[str, bool]:
    f = Fields(body)
    value = f.data.get("is_read")
    if "is_read" not in f.data:
        f.fail("is_read", "Required.")
    return f.finish({"is_read": _flag(value)})
