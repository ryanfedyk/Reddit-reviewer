"""Orchestrates a scan: discover -> draft -> persist -> notify."""

from __future__ import annotations

import logging
import time

from . import storage as db
from .config import settings
from .drafter import try_generate_draft
from .notifier import notify_new_drafts
from .reddit_client import discover_items

log = logging.getLogger("reddit_reviewer.scanner")


def run_scan() -> dict:
    """Run one full scan cycle. Returns a summary dict.

    This is synchronous (PRAW + SMTP are blocking); callers running inside an
    event loop should dispatch it via asyncio.to_thread.
    """
    if not settings.reddit_configured:
        return {"ok": False, "reason": "reddit_not_configured", "new": 0}

    started = time.time()
    items = discover_items()
    new_items: list[dict] = []

    for item in items:
        if db.item_exists(item["id"]):
            continue
        draft, error = try_generate_draft(item)
        item["draft"] = draft
        item["error"] = error
        item["status"] = "pending"
        item["discovered_at"] = time.time()
        db.insert_item(item)
        new_items.append(item)

    if new_items:
        notify_new_drafts(len(new_items), sample=new_items)

    summary = {
        "ok": True,
        "new": len(new_items),
        "scanned": len(items),
        "elapsed": round(time.time() - started, 2),
    }
    log.info("scan complete: %s", summary)
    return summary
