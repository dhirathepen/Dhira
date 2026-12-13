from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import current_app, g, request

from app.exceptions import HttpError
from app.extensions import get_database_client
from app.security import (
    consume_login_attempt,
    delete_session,
    issue_session,
    revoke_other_sessions,
    session_cookie_name,
)


_dummy_password_hash: str | None = None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    salt = _b64url(secrets.token_bytes(16))
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=16384,
        r=8,
        p=1,
        dklen=64,
        maxmem=64 * 1024 * 1024,
    )
    return f"scrypt$16384$8$1${salt}${_b64url(derived)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = map(int, parts[1:4])
        salt = parts[4].encode("utf-8")
        expected = _unb64url(parts[5])
        if n < 2 or not expected or not salt:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, OverflowError):
        return False


def burn_password_check(password: str) -> None:
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = hash_password(secrets.token_hex(24))
    verify_password(password, _dummy_password_hash)


def cookie_settings() -> dict[str, Any]:
    return {
        "httponly": True,
        "samesite": "Lax",
        "secure": current_app.config["COOKIE_SECURE"],
        "path": "/",
        "max_age": current_app.config["SESSION_TTL_DAYS"] * 24 * 60 * 60,
    }


def set_login_cookie(response, raw_token: str):
    response.set_cookie(session_cookie_name(), raw_token, **cookie_settings())
    return response


def clear_login_cookie(response):
    response.delete_cookie(
        session_cookie_name(),
        httponly=True,
        samesite="Lax",
        secure=current_app.config["COOKIE_SECURE"],
        path="/",
    )
    return response


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    client = get_database_client()
    result = (
        client.table("admins")
        .select("id,username,password_hash,failed_attempts,locked_until,last_login_at")
        .eq("username", username.lower())
        .limit(1)
        .execute()
    )
    admins = result.data or []
    if not admins:
        burn_password_check(password)
        if not consume_login_attempt():
            raise HttpError(
                429,
                "Too many sign-in attempts. Please wait 15 minutes and try again.",
            )
        return None

    admin = admins[0]
    locked_until = admin.get("locked_until")
    if locked_until:
        lock_date = datetime.fromisoformat(locked_until.replace("Z", "+00:00"))
        if lock_date > datetime.now(timezone.utc):
            if not consume_login_attempt():
                raise HttpError(
                    429,
                    "Too many sign-in attempts. Please wait 15 minutes and try again.",
                )
            raise HttpError(
                429,
                "Too many failed attempts. Please try again in 15 minutes.",
            )

    if not verify_password(password, admin.get("password_hash")):
        attempts = int(admin.get("failed_attempts") or 0) + 1
        lock = attempts >= 5
        update = {
            "failed_attempts": 0 if lock else attempts,
            "locked_until": None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if lock:
            update["locked_until"] = (
                datetime.now(timezone.utc) + timedelta(minutes=15)
            ).isoformat()
        client.table("admins").update(update).eq("id", admin["id"]).execute()
        if not consume_login_attempt():
            raise HttpError(
                429,
                "Too many sign-in attempts. Please wait 15 minutes and try again.",
            )
        if lock:
            raise HttpError(
                429,
                "Too many failed attempts. Please try again in 15 minutes.",
            )
        return None

    client.table("admins").update(
        {
            "failed_attempts": 0,
            "locked_until": None,
            "last_login_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    ).eq("id", admin["id"]).execute()
    return admin


def start_login_session(admin_id: int) -> str:
    delete_session(getattr(g, "auth_session_id", None))
    return issue_session(
        admin_id,
        request.remote_addr,
        request.headers.get("User-Agent", ""),
    )


def change_password(admin_id: int, current: str, new: str) -> None:
    client = get_database_client()
    result = (
        client.table("admins")
        .select("id,password_hash")
        .eq("id", admin_id)
        .limit(1)
        .execute()
    )
    admins = result.data or []
    if not admins:
        raise HttpError(401, "Please sign in again.")
    admin = admins[0]
    if not verify_password(current, admin["password_hash"]):
        raise HttpError(
            400,
            "Your current password is incorrect.",
            {"current_password": "Your current password is incorrect."},
        )
    if verify_password(new, admin["password_hash"]):
        raise HttpError(
            400,
            "Choose a password you have not used before.",
            {"new_password": "Choose a password you have not used before."},
        )
    client.table("admins").update(
        {"password_hash": hash_password(new)}
    ).eq("id", admin_id).execute()
    revoke_other_sessions(admin_id, getattr(g, "auth_session_id", None))
