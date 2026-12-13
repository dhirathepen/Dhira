from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import BadRequest, HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from app.exceptions import HttpError
from app.security import attach_api_security


def _origins() -> list[str]:
    return [
        value.strip().rstrip("/")
        for value in os.getenv("ALLOWED_ORIGINS", "").split(",")
        if value.strip()
    ]


def create_app(test_config: dict | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    environment = os.getenv(
        "FLASK_ENV",
        "production" if os.getenv("VERCEL") else os.getenv("NODE_ENV", "development"),
    )
    app.config.from_mapping(
        DB_HOST=os.getenv("DB_HOST", "").strip(),
        DB_PORT=int(os.getenv("DB_PORT", "5432")),
        DB_NAME=os.getenv("DB_NAME", "postgres").strip(),
        DB_USER=os.getenv("DB_USER", "postgres").strip(),
        DB_PASSWORD=os.getenv("DB_PASSWORD", ""),
        IP_HASH_SECRET=os.getenv("IP_HASH_SECRET", ""),
        ALLOWED_ORIGINS=_origins(),
        ENVIRONMENT=environment,
        SESSION_COOKIE_NAME=os.getenv("SESSION_COOKIE_NAME", "dhira_sid"),
        SESSION_TTL_DAYS=int(os.getenv("SESSION_TTL_DAYS", "7")),
        COOKIE_SECURE=os.getenv(
            "COOKIE_SECURE", str(environment == "production")
        ).lower() in {"1", "true", "yes", "on"},
        MAX_UPLOAD_MB=int(os.getenv("MAX_UPLOAD_MB", "8")),
        STORAGE_BUCKET=os.getenv("STORAGE_BUCKET", "site-images"),
        JSON_SORT_KEYS=False,
        MAX_CONTENT_LENGTH=max(
            1024 * 1024,
            int(os.getenv("MAX_UPLOAD_MB", "8")) * 1024 * 1024 + 1024 * 1024,
        ),
    )
    if test_config:
        app.config.update(test_config)

    trusted_hops = os.getenv("TRUST_PROXY", "1")
    try:
        hops = max(0, int(trusted_hops))
    except ValueError:
        hops = 1 if trusted_hops.lower() == "true" else 0
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    CORS(
        app,
        origins=app.config["ALLOWED_ORIGINS"],
        supports_credentials=True,
        allow_headers=["Content-Type", "X-CSRF-Token"],
        expose_headers=["X-CSRF-Token"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        max_age=600,
    )

    from app.blueprints.health import health
    from app.blueprints.auth import auth
    from app.blueprints.public import public
    from app.blueprints.admin import admin

    app.register_blueprint(health, url_prefix="/api")
    app.register_blueprint(auth, url_prefix="/api/auth")
    app.register_blueprint(public, url_prefix="/api")
    app.register_blueprint(admin, url_prefix="/api/admin")

    attach_api_security(app)

    @app.errorhandler(HttpError)
    def handle_http_error(error: HttpError):
        payload = {"error": str(error)}
        if error.fields:
            payload["fields"] = error.fields
        return jsonify(payload), error.status

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(_error):
        message = (
            f"Image is too large. The limit is {app.config['MAX_UPLOAD_MB']} MB."
            if request.mimetype == "multipart/form-data"
            else "That request is too large."
        )
        return jsonify({"error": message}), 413

    @app.errorhandler(BadRequest)
    def handle_bad_request(_error):
        return jsonify({"error": "The request body is not valid JSON."}), 400

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        if request.path.startswith("/api"):
            message = "API route not found." if error.code == 404 else error.description
            return jsonify({"error": message}), error.code or 500
        return error

    @app.errorhandler(RuntimeError)
    def handle_runtime_error(error: RuntimeError):
        logging.exception("[bootstrap] %s", error)
        if request.path.startswith("/api"):
            return jsonify(
                {"error": "The site is temporarily unavailable.", "code": "DATABASE_CONFIG"}
            ), 503
        return "The site is temporarily unavailable.", 503

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        error_code = getattr(error, "code", "")
        if error_code in {"23505", "23503", "23502"}:
            message = (
                "That item is still in use somewhere else."
                if error_code == "23503"
                else "That value is already in use."
            )
            return jsonify({"error": message}), 409
        logging.exception("[error] unhandled request exception")
        if request.path.startswith("/api"):
            return jsonify({"error": "Something went wrong on the server."}), 500
        raise error

    return app


app = create_app()
