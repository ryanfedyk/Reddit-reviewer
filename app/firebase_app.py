"""Lazy Firebase Admin initialization, shared by auth and Firestore storage.

On Cloud Run, Application Default Credentials are picked up automatically. For
local use against the Firestore emulator, set FIRESTORE_EMULATOR_HOST.
"""

from __future__ import annotations

from typing import Any

from .config import settings

_app: Any = None
_db: Any = None


def get_app():
    global _app
    if _app is None:
        import firebase_admin

        try:
            _app = firebase_admin.get_app()
        except ValueError:
            options = {}
            if settings.firebase_project_id:
                options["projectId"] = settings.firebase_project_id
            _app = firebase_admin.initialize_app(options=options or None)
    return _app


def get_firestore():
    global _db
    if _db is None:
        from firebase_admin import firestore

        _db = firestore.client(get_app())
    return _db


def verify_id_token(token: str) -> dict:
    from firebase_admin import auth

    return auth.verify_id_token(token, app=get_app())
