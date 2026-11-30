from __future__ import annotations

from typing import Any


def ensure_defaults(client: Any) -> None:
    for row in (
        {
            "slug": "wits",
            "name": "Wits",
            "description": "Short, clever pieces that play with ideas and language.",
            "sort_order": 1,
        },
        {
            "slug": "book-notes",
            "name": "Book Notes",
            "description": "Notes from inside a work in progress.",
            "sort_order": 2,
        },
    ):
        client.table("categories").upsert(
            row, on_conflict="slug", ignore_duplicates=True
        ).execute()

    books = client.table("books").select("id", count="exact", head=True).execute()
    if not books.count:
        client.table("books").insert(
            {
                "title": "The Book",
                "subtitle": "A work in progress",
                "introduction": (
                    "Notes from inside a work in progress — the writing, the doubt, "
                    "the discoveries, and everything that happens in between."
                ),
                "synopsis": "",
                "progress_percent": 42,
                "progress_note": "First draft",
                "status": "drafting",
            }
        ).execute()

    author = client.table("author_profile").select("id").eq("id", 1).limit(1).execute()
    if not author.data:
        client.table("author_profile").upsert(
            {
                "id": 1,
                "name": "Mohith",
                "pen_name": "Dhira",
                "tagline": "A jack of all trades, master of none.",
                "introduction": (
                    "This is Mohith.\nA man with a billion dots scattered across the "
                    "infinite sky of English stars, forever searching for constellations "
                    "in words, meaning in silence, and stories in the ordinary.\n\n"
                    "Not merely to master books, but to become a great storyteller; "
                    "not simply to write words, but to leave something behind in them."
                    "\n\nWriting as Dhira."
                ),
                "social_links": {},
            },
            on_conflict="id",
            ignore_duplicates=True,
        ).execute()
