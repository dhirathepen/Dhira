from __future__ import annotations

from flask import Blueprint, g, jsonify, make_response

from app.exceptions import HttpError
from app.http import request_body
from app.schemas import parse_login, parse_password_change
from app.security import consume_login_attempt, delete_session, require_admin
from app.services.auth import (
    authenticate,
    change_password,
    clear_login_cookie,
    set_login_cookie,
    start_login_session,
)

auth = Blueprint("auth", __name__)


@auth.post("/login")
def login():
    try:
        data = parse_login(request_body())
    except HttpError:
        if not consume_login_attempt():
            raise HttpError(
                429,
                "Too many sign-in attempts. Please wait 15 minutes and try again.",
            )
        raise
    admin = authenticate(data["username"], data["password"])
    if not admin:
        return jsonify({"error": "Invalid username or password."}), 401
    raw_token = start_login_session(admin["id"])
    response = make_response(
        jsonify({"admin": {"id": admin["id"], "username": admin["username"]}})
    )
    return set_login_cookie(response, raw_token)


@auth.post("/logout")
def logout():
    delete_session(getattr(g, "auth_session_id", None))
    response = make_response(jsonify({"message": "Signed out."}))
    return clear_login_cookie(response)


@auth.get("/me")
@require_admin
def me():
    return jsonify(
        {
            "admin": {
                "id": g.admin["id"],
                "username": g.admin["username"],
                "last_login_at": g.admin.get("last_login_at"),
            }
        }
    )


@auth.post("/password")
@require_admin
def password():
    data = parse_password_change(request_body())
    change_password(
        g.admin["id"],
        data["current_password"],
        data["new_password"],
    )
    return jsonify(
        {"message": "Password updated. Other sessions have been signed out."}
    )
