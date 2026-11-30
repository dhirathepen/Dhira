#!/usr/bin/env python3
"""Create an administrator or reset an existing administrator's password."""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from app.services.auth import hash_password


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", help="Admin username (or ADMIN_USERNAME environment variable)")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Replace the password if this admin account already exists.",
    )
    return parser.parse_args()


def password_value() -> str:
    password = os.getenv("ADMIN_PASSWORD", "")
    if password:
        return password
    password = getpass.getpass("Password (at least 10 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    return password


def main() -> int:
    load_dotenv()
    args = parse_args()
    username = (args.username or os.getenv("ADMIN_USERNAME", "")).strip().lower()
    if not username:
        username = input("Admin username: ").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,50}", username):
        raise ValueError(
            "Username must be 3-50 characters using letters, numbers, dot, dash or underscore."
        )

    password = password_value()
    if not 10 <= len(password) <= 200:
        raise ValueError("Password must be between 10 and 200 characters.")

    url = os.getenv("SUPABASE_URL", "").strip()
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not service_key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before managing admins.")

    client = create_client(url, service_key)
    existing = (
        client.table("admins")
        .select("id")
        .eq("username", username)
        .limit(1)
        .execute()
        .data
        or []
    )
    if existing:
        if not args.reset_password:
            raise ValueError(
                f'An admin named "{username}" already exists. '
                "Use --reset-password to replace its password."
            )
        admin_id = existing[0]["id"]
        client.table("admins").update(
            {
                "password_hash": hash_password(password),
                "failed_attempts": 0,
                "locked_until": None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        ).eq("id", admin_id).execute()
        client.table("sessions").delete().eq("admin_id", admin_id).execute()
        print(f'Password reset for "{username}". All sessions were signed out.')
    else:
        client.table("admins").insert(
            {"username": username, "password_hash": hash_password(password)}
        ).execute()
        print(f'Admin "{username}" created. Sign in at /admin')
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Admin management failed: {error}", file=sys.stderr)
        raise SystemExit(1)
