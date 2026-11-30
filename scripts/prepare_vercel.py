#!/usr/bin/env python3
"""Prepare the unchanged frontend files for Vercel's static asset CDN."""

from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "frontend"
DESTINATION = ROOT / "public"


def main() -> None:
    if not SOURCE.is_dir():
        raise FileNotFoundError(f"Frontend directory does not exist: {SOURCE}")
    shutil.copytree(SOURCE, DESTINATION, dirs_exist_ok=True)


if __name__ == "__main__":
    main()
