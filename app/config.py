"""Application configuration, loaded from environment / `.env`."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Reddit ---
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_username: str = ""
    reddit_password: str = ""
    reddit_user_agent: str = "reddit-reviewer/0.1"

    # --- Scanning ---
    scan_interval_minutes: int = 15
    monitor_replies: bool = True
    monitor_mentions: bool = True
    keyword_subreddits: str = ""  # comma-separated, no "r/"
    keywords: str = ""  # comma-separated
    only_unanswered: bool = True
    max_items_per_scan: int = 25

    # --- Gemini ---
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    draft_style: str = (
        "Write a friendly, concise, genuinely helpful reply in my voice. "
        "Be conversational and natural, not corporate. Match the tone of the thread."
    )

    # --- Email (SMTP) ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_to: str = ""

    # --- Server ---
    host: str = "127.0.0.1"
    port: int = 8000
    app_base_url: str = "http://127.0.0.1:8000"
    # Run the in-process periodic scan loop. Disable on Cloud Run (use the
    # /api/cron/scan endpoint driven by Cloud Scheduler instead).
    background_scan: bool = True

    # --- Storage backend: "sqlite" (local) or "firestore" (Cloud Run) ---
    storage_backend: str = "sqlite"
    firestore_collection: str = "reddit_reviewer_items"

    # --- Auth (Firebase) ---
    # When disabled (local default), the API is open and the UI skips login.
    # Enable on Cloud Run so only your Google account can use it.
    auth_enabled: bool = False
    allowed_emails: str = ""  # comma-separated allowlist of Google accounts
    # Public Firebase web config, surfaced to the browser via /api/web-config.
    firebase_project_id: str = ""
    firebase_api_key: str = ""
    firebase_auth_domain: str = ""
    # Shared secret Cloud Scheduler sends to /api/cron/scan.
    scan_token: str = ""

    # --- Derived helpers ---
    @property
    def reddit_configured(self) -> bool:
        return bool(
            self.reddit_client_id
            and self.reddit_client_secret
            and self.reddit_username
            and self.reddit_password
        )

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host and self.email_to)

    @property
    def keyword_subreddit_list(self) -> list[str]:
        return [s.strip() for s in self.keyword_subreddits.split(",") if s.strip()]

    @property
    def keyword_list(self) -> list[str]:
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]

    @property
    def allowed_email_list(self) -> list[str]:
        return [e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()]

    @property
    def firebase_web_config(self) -> dict:
        return {
            "apiKey": self.firebase_api_key,
            "authDomain": self.firebase_auth_domain
            or (
                f"{self.firebase_project_id}.firebaseapp.com"
                if self.firebase_project_id
                else ""
            ),
            "projectId": self.firebase_project_id,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
