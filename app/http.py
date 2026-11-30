from __future__ import annotations

from typing import Any

from flask import request

from app.exceptions import HttpError


def request_body() -> dict[str, Any]:
    if request.is_json:
        body = request.get_json(silent=False)
        return body if isinstance(body, dict) else {}
    if request.form:
        return request.form.to_dict()
    return {}


def path_id(value: str, message: str) -> int:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        raise HttpError(404, message) from None
    if numeric <= 0 or not numeric.is_integer():
        raise HttpError(404, message)
    return int(numeric)
