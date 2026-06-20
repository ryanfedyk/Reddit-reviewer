"""Reddit integration via PRAW: discover items to reply to, and post replies."""

from __future__ import annotations

import logging
from typing import Any, Optional

import praw
from praw.models import Comment

from .config import settings

log = logging.getLogger("reddit_reviewer.reddit")

_reddit: Optional[praw.Reddit] = None


def get_reddit() -> praw.Reddit:
    """Lazily build an authenticated PRAW client."""
    global _reddit
    if _reddit is None:
        if not settings.reddit_configured:
            raise RuntimeError(
                "Reddit is not configured. Set REDDIT_* values in your .env."
            )
        _reddit = praw.Reddit(
            client_id=settings.reddit_client_id,
            client_secret=settings.reddit_client_secret,
            username=settings.reddit_username,
            password=settings.reddit_password,
            user_agent=settings.reddit_user_agent,
        )
        _reddit.validate_on_submit = True
    return _reddit


def _me() -> str:
    return settings.reddit_username.lower()


def _already_replied_by_me(comment: Comment) -> bool:
    """True if I've already left a reply directly under this comment."""
    try:
        comment.refresh()
        for reply in comment.replies:
            author = getattr(reply, "author", None)
            if author and author.name.lower() == _me():
                return True
    except Exception as exc:  # pragma: no cover - network/permission issues
        log.warning("could not check replies for %s: %s", comment.id, exc)
    return False


def _build_context(comment: Comment) -> dict[str, Any]:
    """Assemble thread context (title, post body, parent, the comment itself)."""
    lines: list[str] = []
    title = None
    subreddit = None
    try:
        submission = comment.submission
        subreddit = submission.subreddit.display_name
        title = submission.title
        lines.append(f"Subreddit: r/{subreddit}")
        lines.append(f"Post title: {title}")
        if getattr(submission, "selftext", ""):
            lines.append(f"Post body: {submission.selftext[:800]}")
    except Exception as exc:  # pragma: no cover
        log.debug("no submission context for %s: %s", comment.id, exc)

    try:
        parent = comment.parent()
        if isinstance(parent, Comment):
            parent_author = getattr(parent, "author", None)
            who = parent_author.name if parent_author else "unknown"
            tag = " (this is your comment)" if who.lower() == _me() else ""
            lines.append(f"Parent comment by u/{who}{tag}: {parent.body[:800]}")
    except Exception as exc:  # pragma: no cover
        log.debug("no parent context for %s: %s", comment.id, exc)

    author = getattr(comment, "author", None)
    who = author.name if author else "unknown"
    lines.append(f"Comment to reply to (by u/{who}): {comment.body}")

    return {
        "subreddit": subreddit,
        "title": title,
        "context": "\n".join(lines),
    }


def _normalize(comment: Comment, item_type: str) -> dict[str, Any]:
    ctx = _build_context(comment)
    author = getattr(comment, "author", None)
    return {
        "id": comment.id,
        "type": item_type,
        "subreddit": ctx["subreddit"],
        "author": author.name if author else None,
        "permalink": f"https://www.reddit.com{comment.permalink}",
        "title": ctx["title"],
        "body": comment.body,
        "context": ctx["context"],
        "created_utc": getattr(comment, "created_utc", None),
    }


def _is_own(comment: Comment) -> bool:
    author = getattr(comment, "author", None)
    return bool(author and author.name.lower() == _me())


def discover_items() -> list[dict[str, Any]]:
    """Collect candidate comments to reply to, based on configured monitors.

    Returns normalized item dicts. Deduplication against already-seen items is
    the caller's responsibility (see scanner.run_scan).
    """
    reddit = get_reddit()
    limit = settings.max_items_per_scan
    found: dict[str, dict[str, Any]] = {}

    def consider(comment: Comment, item_type: str) -> None:
        if comment.id in found:
            return
        if _is_own(comment):
            return
        if settings.only_unanswered and _already_replied_by_me(comment):
            return
        found[comment.id] = _normalize(comment, item_type)

    if settings.monitor_replies:
        try:
            for c in reddit.inbox.comment_replies(limit=limit):
                consider(c, "comment_reply")
        except Exception as exc:  # pragma: no cover
            log.warning("comment_replies scan failed: %s", exc)
        try:
            for c in reddit.inbox.submission_replies(limit=limit):
                consider(c, "submission_reply")
        except Exception as exc:  # pragma: no cover
            log.warning("submission_replies scan failed: %s", exc)

    if settings.monitor_mentions:
        try:
            for c in reddit.inbox.mentions(limit=limit):
                if isinstance(c, Comment):
                    consider(c, "mention")
        except Exception as exc:  # pragma: no cover
            log.warning("mentions scan failed: %s", exc)

    subs = settings.keyword_subreddit_list
    keywords = settings.keyword_list
    if subs and keywords:
        try:
            multi = reddit.subreddit("+".join(subs))
            for c in multi.comments(limit=limit * len(subs)):
                body = (c.body or "").lower()
                if any(kw in body for kw in keywords):
                    consider(c, "keyword")
        except Exception as exc:  # pragma: no cover
            log.warning("keyword scan failed: %s", exc)

    return list(found.values())


def post_reply(comment_id: str, text: str) -> str:
    """Post `text` as a reply to the given comment. Returns the new reply id."""
    reddit = get_reddit()
    comment = reddit.comment(id=comment_id)
    reply = comment.reply(text)
    return reply.id


def whoami() -> Optional[str]:
    """Return the authenticated username, or None if not configured/reachable."""
    if not settings.reddit_configured:
        return None
    try:
        return str(get_reddit().user.me())
    except Exception as exc:  # pragma: no cover
        log.warning("whoami failed: %s", exc)
        return None
