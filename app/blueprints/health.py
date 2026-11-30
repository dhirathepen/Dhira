from __future__ import annotations

import hmac
import logging
import os
from datetime import datetime, timezone

from flask import Blueprint, current_app, g, jsonify, request

from app.exceptions import HttpError
from app.extensions import get_supabase
from app.services.defaults import ensure_defaults

health = Blueprint("health", __name__)


@health.get("/health")
def api_health():
    return jsonify({"status": "ok", "time": datetime.now(timezone.utc).isoformat()})


@health.get("/csrf")
def csrf():
    return jsonify({"csrfToken": g.csrf_token})


@health.get("/migrate")
def migration_status():
    expected = current_app.config["MIGRATE_TOKEN"] or current_app.config["IP_HASH_SECRET"]
    provided = request.args.get("token", "")
    if not expected or not hmac.compare_digest(provided, expected):
        return jsonify({"error": "Not found."}), 404

    result = {"ok": False}
    try:
        client = get_supabase()
        client.table("admins").select("id").limit(1).execute()
        if request.args.get("unlock") == "1":
            result["unlocked"] = True
        result.update({"ok": True, "batch": 0, "applied": [], "pending": []})
        try:
            ensure_defaults(client)
            result["seeded"] = True
        except Exception as error:
            logging.exception("[migration status] default seed check failed")
            result["seedError"] = str(error)
    except Exception as error:
        logging.exception("[migration status] schema readiness check failed")
        result["error"] = str(error)
        result["code"] = getattr(error, "code", None)
    return jsonify(result), 200 if result["ok"] else 500


@health.get("/cron/cleanup-sessions")
def cleanup_sessions():
    expected = os.getenv("CRON_SECRET", "")
    provided = request.headers.get("Authorization", "")
    if not expected or not hmac.compare_digest(provided, f"Bearer {expected}"):
        raise HttpError(401, "Unauthorized.")

    client = get_supabase()
    expired = (
        client.table("sessions")
        .select("id")
        .lt("expires_at", datetime.now(timezone.utc).isoformat())
        .execute()
    )
    count = len(expired.data or [])
    if count:
        client.table("sessions").delete().lt(
            "expires_at", datetime.now(timezone.utc).isoformat()
        ).execute()
    client.table("rate_limit_buckets").delete().lt(
        "expires_at", datetime.now(timezone.utc).isoformat()
    ).execute()
    return jsonify({"ok": True, "sessions_deleted": count})
