"""Email notifications via SMTP when new drafts are ready for review."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from .config import settings

log = logging.getLogger("reddit_reviewer.notifier")


def notify_new_drafts(count: int, sample: list[dict] | None = None) -> bool:
    """Send an email announcing `count` new drafts. Returns True if sent."""
    if not settings.email_configured:
        log.info("email not configured; skipping notification")
        return False
    if count <= 0:
        return False

    sample = sample or []
    lines = [
        f"Reddit Reviewer drafted {count} new repl"
        + ("y" if count == 1 else "ies")
        + " for your review.",
        "",
        f"Review and post here: {settings.app_base_url}",
        "",
    ]
    for item in sample[:5]:
        author = item.get("author") or "someone"
        sub = item.get("subreddit") or "?"
        lines.append(f"  • u/{author} in r/{sub}: {(item.get('body') or '')[:120]}")
    body = "\n".join(lines)

    msg = EmailMessage()
    msg["Subject"] = f"Reddit Reviewer: {count} new draft(s) ready"
    msg["From"] = settings.email_from or settings.smtp_user
    msg["To"] = settings.email_to
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            server.ehlo()
            try:
                server.starttls()
                server.ehlo()
            except smtplib.SMTPNotSupportedError:
                log.debug("server does not support STARTTLS; continuing")
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        log.info("notification email sent to %s", settings.email_to)
        return True
    except Exception as exc:  # pragma: no cover - network issues
        log.error("failed to send notification email: %s", exc)
        return False
