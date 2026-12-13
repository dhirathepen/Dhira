from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse

from flask import current_app, g, jsonify, make_response, request

from app.exceptions import HttpError
from app.extensions import get_database_client

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_COOKIE = "dhira_csrf"
SESSION_COOKIE = "dhira_sid"


def _secret() -> bytes:
    secret = current_app.config.get("IP_HASH_SECRET") or ""
    if not secret:
        raise RuntimeError("IP_HASH_SECRET must be configured.")
    return secret.encode("utf-8")


def hash_ip(ip: str | None) -> str:
    return hmac.new(_secret(), str(ip or "unknown").encode("utf-8"), hashlib.sha256).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_is_valid(value: str | None) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{40,64}", value) is not None


def same_origin_allowed() -> bool:
    origin = request.headers.get("Origin")
    if not origin:
        return True
    try:
        parsed = urlparse(origin)
        if not parsed.scheme or not parsed.netloc:
            return False
        normalized = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    except ValueError:
        return False
    allowed = current_app.config["ALLOWED_ORIGINS"]
    return normalized in allowed or parsed.netloc == request.host


def _cookie_settings() -> dict[str, object]:
    return {
        "secure": current_app.config["COOKIE_SECURE"],
        "samesite": "Lax",
        "path": "/",
    }


def _session_cookie_settings() -> dict[str, object]:
    settings = _cookie_settings()
    settings["httponly"] = True
    settings["max_age"] = current_app.config["SESSION_TTL_DAYS"] * 24 * 60 * 60
    return settings


def session_cookie_name() -> str:
    return current_app.config.get("SESSION_COOKIE_NAME", SESSION_COOKIE)


def issue_session(admin_id: int, ip: str | None, user_agent: str) -> str:
    raw_token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=current_app.config["SESSION_TTL_DAYS"])
    get_database_client().table("sessions").insert(
        {
            "token_hash": hash_token(raw_token),
            "admin_id": admin_id,
            "expires_at": expires.isoformat(),
            "ip_hash": hash_ip(ip),
            "user_agent": user_agent[:300],
        }
    ).execute()
    return raw_token


def delete_session(session_id: int | None) -> None:
    if session_id is not None:
        get_database_client().table("sessions").delete().eq("id", session_id).execute()


def revoke_other_sessions(admin_id: int, keep_session_id: int | None) -> None:
    query = get_database_client().table("sessions").delete().eq("admin_id", admin_id)
    if keep_session_id is not None:
        query = query.neq("id", keep_session_id)
    query.execute()


def require_admin(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        if not getattr(g, "admin", None):
            raise HttpError(401, "Please sign in to continue.")
        return handler(*args, **kwargs)

    return wrapped


def _consume(scope: str, limit: int, seconds: int) -> bool:
    ip_hash = hash_ip(request.remote_addr)
    try:
        response = get_database_client().rpc(
            "consume_rate_limit",
            {
                "p_scope": scope,
                "p_key_hash": ip_hash,
                "p_window_seconds": seconds,
                "p_limit": limit,
            },
        ).execute()
    except Exception:
        # Rate limiting intentionally fails open so a database problem cannot take down the whole API.
        logging.exception("Rate limiter RPC failed; allowing request through.")
        return True
    value = response.data
    if isinstance(value, list):
        value = value[0] if value else False
    return value is True


def consume_login_attempt() -> bool:
    return _consume("auth", 12, 15 * 60)


def consume_contact_attempt() -> bool:
    return _consume("contact", 8, 60 * 60)


def consume_upload_attempt() -> bool:
    return _consume("upload", 80, 60 * 60)


def attach_api_security(app) -> None:
    @app.before_request
    def api_request_pipeline():
        if not request.path.startswith("/api"):
            return None

        if request.method == "OPTIONS":
            return make_response("", 204)

        if request.content_length and request.mimetype != "multipart/form-data":
            if request.content_length > 1024 * 1024:
                raise HttpError(413, "That request is too large.")

        csrf = request.cookies.get(CSRF_COOKIE, "")
        if not token_is_valid(csrf):
            csrf = secrets.token_urlsafe(32)
            g.new_csrf_cookie = True
        g.csrf_token = csrf

        if request.path in {"/api/health", "/api/csrf"}:
            return None

        if request.method not in SAFE_METHODS:
            if not same_origin_allowed():
                raise HttpError(403, "This request came from an untrusted origin.")
            header = request.headers.get("X-CSRF-Token", "")
            if not token_is_valid(header):
                raise HttpError(
                    403,
                    "Your security token is missing or expired. Refresh the page and try again.",
                )
            if not hmac.compare_digest(header, csrf):
                raise HttpError(
                    403,
                    "Your security token is invalid. Refresh the page and try again.",
                )

        g.admin = None
        g.auth_session_id = None
        raw_token = request.cookies.get(session_cookie_name(), "")
        if 20 <= len(raw_token) <= 200:
            response = (
                get_database_client()
                .table("sessions")
                .select(
                    "id,expires_at,admins!inner(id,username,last_login_at)"
                )
                .eq("token_hash", hash_token(raw_token))
                .gt("expires_at", datetime.now(timezone.utc).isoformat())
                .limit(1)
                .execute()
            )
            sessions = response.data or []
            if sessions:
                session = sessions[0]
                admin = session.get("admins")
                if isinstance(admin, list):
                    admin = admin[0] if admin else None
                if admin:
                    g.admin = admin
                    g.auth_session_id = session["id"]
                else:
                    g.clear_session_cookie = True
            else:
                g.clear_session_cookie = True

        if not _consume("api", 600, 60):
            raise HttpError(429, "Too many requests. Please slow down for a moment.")
        return None

    @app.after_request
    def api_response_security(response):
        if request.path.startswith("/api"):
            if not request.path.startswith("/api/images/"):
                response.headers["Cache-Control"] = "no-store"
            if hasattr(g, "csrf_token"):
                response.headers["X-CSRF-Token"] = g.csrf_token
            if getattr(g, "new_csrf_cookie", False):
                response.set_cookie(
                    CSRF_COOKIE,
                    g.csrf_token,
                    max_age=30 * 24 * 60 * 60,
                    httponly=False,
                    **_cookie_settings(),
                )
            if getattr(g, "clear_session_cookie", False):
                response.delete_cookie(
                    session_cookie_name(),
                    httponly=True,
                    **_cookie_settings(),
                )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            content_security_policy = (
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src 'self' https://fonts.gstatic.com data:; "
                "img-src 'self' data: blob: https:; connect-src 'self'; "
                "object-src 'none'; frame-src 'self'; base-uri 'self'; "
                "form-action 'self'; frame-ancestors 'self'"
            )
            if current_app.config.get("ENVIRONMENT") == "production":
                content_security_policy += "; upgrade-insecure-requests"
            response.headers["Content-Security-Policy"] = content_security_policy
            if current_app.config.get("ENVIRONMENT") == "production":
                response.headers["Strict-Transport-Security"] = (
                    "max-age=15552000; includeSubDomains"
                )
        return response
