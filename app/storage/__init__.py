"""Storage dispatcher: selects SQLite (local) or Firestore (Cloud Run).

Controlled by STORAGE_BACKEND. The backend module is imported lazily so local
runs never need the Firestore/Firebase dependencies and vice versa.
"""

from __future__ import annotations

from ..config import settings

if settings.storage_backend == "firestore":
    from . import firestore_backend as _backend
else:
    from . import sqlite_backend as _backend

VALID_STATUSES = _backend.VALID_STATUSES
init_db = _backend.init_db
item_exists = _backend.item_exists
insert_item = _backend.insert_item
get_item = _backend.get_item
list_items = _backend.list_items
counts_by_status = _backend.counts_by_status
update_draft = _backend.update_draft
set_status = _backend.set_status
