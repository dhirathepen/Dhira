from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, g, jsonify

from app.extensions import _clean_env, get_database_client

health = Blueprint("health", __name__)


@health.get("/health")
def api_health():
    env_status = {
        "SUPABASE_URL": bool(_clean_env("SUPABASE_URL")),
        "SUPABASE_SERVICE_ROLE_KEY": bool(_clean_env("SUPABASE_SERVICE_ROLE_KEY")),
    }
    try:
        get_database_client().table("rate_limit_buckets").select("scope").limit(1).execute()
        return jsonify({"status": "ok", "environment": env_status, "database": "ok"})
    except Exception as error:
        # Keep health output safe even if a third party error happens to echo a configured key.
        safe_error = str(error)
        for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
            secret = _clean_env(name)
            if secret:
                safe_error = safe_error.replace(secret, "[redacted]")
        current_app.logger.exception("Health check Supabase query failed.")
        return jsonify({"status": "error", "environment": env_status, "database": "error", "error": safe_error}), 503


@health.get("/csrf")
def csrf():
    return jsonify({"csrfToken": g.csrf_token})
