"""FastAPI auth dependencies.

Two gates:
  * require_user      — Firebase ID token, restricted to the allowlist. Used by
                        the UI-facing API. A no-op when AUTH_ENABLED is false.
  * require_scan_token — shared secret for the Cloud Scheduler cron endpoint.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import Header, HTTPException

from .config import settings
from .firebase_app import verify_id_token

log = logging.getLogger("reddit_reviewer.auth")

_LOCAL_USER = {"email": "local@dev", "uid": "local", "name": "Local Dev"}


async def require_user(authorization: Optional[str] = Header(None)) -> dict:
    """Verify a Firebase ID token and enforce the email allowlist."""
    if not settings.auth_enabled:
        return _LOCAL_USER

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.split(" ", 1)[1].strip()

    try:
        decoded = verify_id_token(token)
    except Exception as exc:  # invalid/expired token
        log.warning("token verification failed: %s", exc)
        raise HTTPException(status_code=401, detail="invalid token")

    email = (decoded.get("email") or "").lower()
    allowlist = settings.allowed_email_list
    if allowlist and email not in allowlist:
        log.warning("rejected non-allowlisted user: %s", email)
        raise HTTPException(status_code=403, detail="account not allowed")
    return decoded


async def require_scan_token(x_scan_token: Optional[str] = Header(None)) -> bool:
    """Authenticate the Cloud Scheduler cron call via a shared secret."""
    if not settings.scan_token:
        raise HTTPException(status_code=503, detail="scan token not configured")
    if x_scan_token != settings.scan_token:
        raise HTTPException(status_code=401, detail="bad scan token")
    return True
