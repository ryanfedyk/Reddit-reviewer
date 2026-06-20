"""Tiny SQLite persistence layer for discovered items and their drafts."""

from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Iterator, Optional

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data"
)
DB_PATH = os.path.join(DATA_DIR, "reviewer.db")

# Item lifecycle:
#   pending   -> draft generated, awaiting your review
#   posted    -> reply posted to Reddit
#   dismissed -> you chose to skip it
VALID_STATUSES = {"pending", "posted", "dismissed"}


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id           TEXT PRIMARY KEY,   -- Reddit comment id (base36)
                type         TEXT NOT NULL,      -- comment_reply | submission_reply | mention | keyword
                subreddit    TEXT,
                author       TEXT,
                permalink    TEXT,
                title        TEXT,
                body         TEXT,               -- the comment we'd reply to
                context      TEXT,               -- thread context fed to the model
                draft        TEXT,               -- current draft text
                status       TEXT NOT NULL DEFAULT 'pending',
                error        TEXT,               -- last error (e.g. drafting failed)
                created_utc  REAL,               -- Reddit comment timestamp
                discovered_at REAL,              -- when we first saw it
                posted_at    REAL,
                posted_id    TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_status ON items(status)")


def item_exists(item_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
        return row is not None


def insert_item(item: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO items
                (id, type, subreddit, author, permalink, title, body, context,
                 draft, status, error, created_utc, discovered_at)
            VALUES (:id, :type, :subreddit, :author, :permalink, :title, :body,
                    :context, :draft, :status, :error, :created_utc, :discovered_at)
            """,
            {
                "id": item["id"],
                "type": item["type"],
                "subreddit": item.get("subreddit"),
                "author": item.get("author"),
                "permalink": item.get("permalink"),
                "title": item.get("title"),
                "body": item.get("body"),
                "context": item.get("context"),
                "draft": item.get("draft", ""),
                "status": item.get("status", "pending"),
                "error": item.get("error"),
                "created_utc": item.get("created_utc"),
                "discovered_at": item.get("discovered_at", time.time()),
            },
        )


def get_item(item_id: str) -> Optional[dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None


def list_items(status: Optional[str] = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM items"
    params: tuple = ()
    if status:
        query += " WHERE status = ?"
        params = (status,)
    query += " ORDER BY discovered_at DESC"
    with _connect() as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def counts_by_status() -> dict[str, int]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM items GROUP BY status"
        ).fetchall()
        return {r["status"]: r["n"] for r in rows}


def update_draft(item_id: str, draft: str, error: Optional[str] = None) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE items SET draft = ?, error = ? WHERE id = ?",
            (draft, error, item_id),
        )


def set_status(item_id: str, status: str, **extra: Any) -> None:
    if status not in VALID_STATUSES:
        raise ValueError(f"invalid status: {status}")
    fields = ["status = ?"]
    params: list[Any] = [status]
    for key, value in extra.items():
        fields.append(f"{key} = ?")
        params.append(value)
    params.append(item_id)
    with _connect() as conn:
        conn.execute(f"UPDATE items SET {', '.join(fields)} WHERE id = ?", params)
