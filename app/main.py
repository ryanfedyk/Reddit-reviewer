"""FastAPI application: background scanning + review/edit/post API + UI."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import storage as db
from .auth import require_scan_token, require_user
from .config import settings
from .drafter import try_generate_draft
from .reddit_client import post_reply, whoami
from .scanner import run_scan

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("reddit_reviewer")

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


async def _scan_loop() -> None:
    """Periodically run scans in a worker thread."""
    interval = max(1, settings.scan_interval_minutes) * 60
    while True:
        try:
            if settings.reddit_configured:
                await asyncio.to_thread(run_scan)
            else:
                log.info("reddit not configured; skipping scheduled scan")
        except asyncio.CancelledError:  # pragma: no cover
            raise
        except Exception as exc:  # pragma: no cover
            log.exception("scheduled scan failed: %s", exc)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = None
    if settings.background_scan:
        task = asyncio.create_task(_scan_loop())
    else:
        log.info("background scan disabled; expecting /api/cron/scan to drive scans")
    log.info("Reddit Reviewer started. Open %s", settings.app_base_url)
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="Reddit Reviewer", lifespan=lifespan)


# --------------------------------------------------------------------------- #
# API models
# --------------------------------------------------------------------------- #
class DraftUpdate(BaseModel):
    draft: str


# --------------------------------------------------------------------------- #
# Public routes (no auth) — needed before the user can sign in
# --------------------------------------------------------------------------- #
@app.get("/api/web-config")
async def web_config():
    """Public Firebase web config + auth flag, consumed by the browser."""
    return {
        "auth_enabled": settings.auth_enabled,
        "firebase": settings.firebase_web_config if settings.auth_enabled else {},
    }


# --------------------------------------------------------------------------- #
# Authenticated API routes
# --------------------------------------------------------------------------- #
@app.get("/api/status")
async def status(user: dict = Depends(require_user)):
    return {
        "reddit_configured": settings.reddit_configured,
        "gemini_configured": settings.gemini_configured,
        "email_configured": settings.email_configured,
        "username": whoami(),
        "scan_interval_minutes": settings.scan_interval_minutes,
        "counts": db.counts_by_status(),
        "user": user.get("email"),
    }


@app.get("/api/drafts")
async def get_drafts(status: str = "pending", user: dict = Depends(require_user)):
    if status == "all":
        return db.list_items()
    return db.list_items(status=status)


@app.put("/api/drafts/{item_id}")
async def edit_draft(
    item_id: str, payload: DraftUpdate, user: dict = Depends(require_user)
):
    item = db.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="item not found")
    db.update_draft(item_id, payload.draft, error=None)
    return db.get_item(item_id)


@app.post("/api/drafts/{item_id}/regenerate")
async def regenerate(item_id: str, user: dict = Depends(require_user)):
    item = db.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="item not found")
    draft, error = await asyncio.to_thread(try_generate_draft, item)
    db.update_draft(item_id, draft, error=error)
    if error:
        raise HTTPException(status_code=502, detail=f"draft failed: {error}")
    return db.get_item(item_id)


@app.post("/api/drafts/{item_id}/post")
async def post(
    item_id: str,
    payload: DraftUpdate | None = None,
    user: dict = Depends(require_user),
):
    item = db.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="item not found")
    if item["status"] == "posted":
        raise HTTPException(status_code=409, detail="already posted")

    text = payload.draft if payload and payload.draft is not None else item["draft"]
    if not (text or "").strip():
        raise HTTPException(status_code=400, detail="draft is empty")

    # Persist any last-second edits before posting.
    if text != item["draft"]:
        db.update_draft(item_id, text, error=None)

    try:
        reply_id = await asyncio.to_thread(post_reply, item_id, text)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"failed to post: {exc}")

    import time

    db.set_status(item_id, "posted", posted_at=time.time(), posted_id=reply_id)
    return db.get_item(item_id)


@app.post("/api/drafts/{item_id}/dismiss")
async def dismiss(item_id: str, user: dict = Depends(require_user)):
    item = db.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="item not found")
    db.set_status(item_id, "dismissed")
    return db.get_item(item_id)


@app.post("/api/scan")
async def manual_scan(user: dict = Depends(require_user)):
    if not settings.reddit_configured:
        raise HTTPException(status_code=400, detail="reddit not configured")
    return await asyncio.to_thread(run_scan)


@app.post("/api/cron/scan")
async def cron_scan(_: bool = Depends(require_scan_token)):
    """Scheduled scan entry point, called by Cloud Scheduler with X-Scan-Token."""
    if not settings.reddit_configured:
        raise HTTPException(status_code=400, detail="reddit not configured")
    return await asyncio.to_thread(run_scan)


# --------------------------------------------------------------------------- #
# Frontend
# --------------------------------------------------------------------------- #
@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
