from __future__ import annotations

import logging
import os
import threading
from typing import Any

from flask import current_app

_pool_lock = threading.Lock()
_supabase_lock = threading.Lock()


def _clean_env(name: str) -> str:
    value = os.getenv(name, "")
    # Deployment dashboards sometimes preserve pasted quotes and line breaks.
    value = value.strip()
    while len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    return value


def get_supabase() -> Any:
    client = current_app.extensions.get("supabase_client")
    if client is not None:
        return client

    with _supabase_lock:
        client = current_app.extensions.get("supabase_client")
        if client is not None:
            return client

        url = _clean_env("SUPABASE_URL")
        key = _clean_env("SUPABASE_SERVICE_ROLE_KEY")
        missing = [name for name, value in (("SUPABASE_URL", url), ("SUPABASE_SERVICE_ROLE_KEY", key)) if not value]
        if missing:
            raise RuntimeError(f"Missing required environment variable(s): {', '.join(missing)}.")
        if not url.startswith("https://") or not url.endswith(".supabase.co"):
            raise RuntimeError("SUPABASE_URL must start with https:// and end with .supabase.co.")

        logging.info("Supabase configuration: URL set: %s, key length: %d", bool(url), len(key))
        from supabase import create_client

        client = create_client(url, key)
        current_app.extensions["supabase_client"] = client
        return client


def get_postgres_pool() -> Any:
    pool = current_app.extensions.get("postgres_pool")
    if pool is not None:
        return pool

    with _pool_lock:
        pool = current_app.extensions.get("postgres_pool")
        if pool is not None:
            return pool

        config = current_app.config
        host = str(config.get("DB_HOST", "")).strip()
        password = str(config.get("DB_PASSWORD", ""))
        if not host or not password:
            raise RuntimeError("DB_HOST and DB_PASSWORD must be configured.")

        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo="",
            kwargs={
                "host": host,
                "port": config["DB_PORT"],
                "dbname": config["DB_NAME"],
                "user": config["DB_USER"],
                "password": password,
                "sslmode": "require",
                "connect_timeout": 10,
            },
            min_size=1,
            max_size=5,
            timeout=10,
        )
        current_app.extensions["postgres_pool"] = pool
        return pool


def get_database_client() -> Any:
    injected = current_app.config.get("DATABASE_CLIENT")
    if injected is not None:
        return injected
    return get_supabase()
