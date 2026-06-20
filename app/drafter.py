"""Draft reply generation using Google Gemini (google-genai SDK)."""

from __future__ import annotations

import logging
from typing import Any, Optional

from .config import settings

log = logging.getLogger("reddit_reviewer.drafter")

_client = None


def _get_client():
    global _client
    if _client is None:
        if not settings.gemini_configured:
            raise RuntimeError(
                "Gemini is not configured. Set GEMINI_API_KEY in your .env."
            )
        # Imported lazily so the app can start without the SDK/key present.
        from google import genai

        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


_SYSTEM_INSTRUCTION = (
    "You draft Reddit replies on behalf of the account owner. "
    "You are given the thread context and the specific comment to reply to. "
    "Write ONLY the reply text — no preamble, no quotes, no markdown headers, "
    "no signature. Keep it appropriate for the subreddit and the conversation. "
    "Never fabricate facts or personal experiences the owner hasn't shared; if "
    "unsure, keep it general and ask a clarifying question.\n\n"
    "Owner's style guidance: {style}"
)


def build_prompt(item: dict[str, Any]) -> str:
    return (
        "Here is the Reddit thread context:\n\n"
        f"{item.get('context', '')}\n\n"
        "Draft a reply to the most recent comment above."
    )


def generate_draft(item: dict[str, Any]) -> str:
    """Generate a draft reply for a normalized item dict. Raises on failure."""
    client = _get_client()
    system = _SYSTEM_INSTRUCTION.format(style=settings.draft_style)
    from google.genai import types

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=build_prompt(item),
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.7,
            max_output_tokens=600,
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise RuntimeError("Gemini returned an empty draft.")
    return text


def try_generate_draft(item: dict[str, Any]) -> tuple[str, Optional[str]]:
    """Non-raising variant: returns (draft, error). On failure draft is ''."""
    try:
        return generate_draft(item), None
    except Exception as exc:  # pragma: no cover - network/SDK issues
        log.warning("draft generation failed for %s: %s", item.get("id"), exc)
        return "", str(exc)
