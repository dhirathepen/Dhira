from __future__ import annotations

import os
import threading
from typing import Any

_client: Any = None
_client_lock = threading.Lock()


def get_supabase() -> Any:
    from flask import current_app

    injected = current_app.config.get("SUPABASE_CLIENT")
    if injected is not None:
        return injected

    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                url = os.getenv("SUPABASE_URL", "").strip()
                key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
                if not url or not key:
                    raise RuntimeError(
                        "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured."
                    )
                from supabase import create_client

                _client = create_client(url, key)
    return _client
