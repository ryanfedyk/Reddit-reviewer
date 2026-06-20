"""Firestore persistence layer (used on Cloud Run). Mirrors sqlite_backend.

Documents live in a single collection keyed by the Reddit comment id. The
public function surface matches sqlite_backend so the dispatcher can swap them.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from ..config import settings
from ..firebase_app import get_firestore

VALID_STATUSES = {"pending", "posted", "dismissed"}

_FIELDS = (
    "type",
    "subreddit",
    "author",
    "permalink",
    "title",
    "body",
    "context",
    "draft",
    "status",
    "error",
    "created_utc",
    "discovered_at",
    "posted_at",
    "posted_id",
)


def _collection():
    return get_firestore().collection(settings.firestore_collection)


def init_db() -> None:
    # Firestore is schemaless; ensure the client initializes early so config
    # problems surface at startup rather than on first write.
    get_firestore()


def item_exists(item_id: str) -> bool:
    return _collection().document(item_id).get().exists


def insert_item(item: dict[str, Any]) -> None:
    doc = _collection().document(item["id"])
    if doc.get().exists:  # mirror SQLite's INSERT OR IGNORE
        return
    data = {k: item.get(k) for k in _FIELDS}
    data["draft"] = item.get("draft", "")
    data["status"] = item.get("status", "pending")
    data["discovered_at"] = item.get("discovered_at", time.time())
    doc.set(data)


def get_item(item_id: str) -> Optional[dict[str, Any]]:
    snap = _collection().document(item_id).get()
    if not snap.exists:
        return None
    data = snap.to_dict() or {}
    data["id"] = snap.id
    return data


def list_items(status: Optional[str] = None) -> list[dict[str, Any]]:
    query = _collection()
    if status:
        query = query.where("status", "==", status)
    items = []
    for snap in query.stream():
        data = snap.to_dict() or {}
        data["id"] = snap.id
        items.append(data)
    # Sort in Python to avoid requiring a composite index.
    items.sort(key=lambda d: d.get("discovered_at") or 0, reverse=True)
    return items


def counts_by_status() -> dict[str, int]:
    counts: dict[str, int] = {}
    for snap in _collection().stream():
        status = (snap.to_dict() or {}).get("status", "pending")
        counts[status] = counts.get(status, 0) + 1
    return counts


def update_draft(item_id: str, draft: str, error: Optional[str] = None) -> None:
    _collection().document(item_id).update({"draft": draft, "error": error})


def set_status(item_id: str, status: str, **extra: Any) -> None:
    if status not in VALID_STATUSES:
        raise ValueError(f"invalid status: {status}")
    payload = {"status": status, **extra}
    _collection().document(item_id).update(payload)
