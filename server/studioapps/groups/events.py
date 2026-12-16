"""Telling other apps what happened.

`emit()` is called inside the transaction that makes a change, so an event is saved with its change
or not at all. Behind StudioHub it goes to the hub, for its activity feed and automations
(hubevents.py). On its own install nothing else listens.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import hubevents
from .eventlist import EVENTS

__all__ = ["EVENTS", "emit", "group_ref", "person_ref"]


def emit(conn: sqlite3.Connection, kind: str, data: dict[str, Any], link: str = "") -> None:
    """Call inside the transaction that makes the change."""
    hubevents.queue(conn, kind, data, link)


def person_ref(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT id, email, name FROM people WHERE id = ?", (person_id,)).fetchone()
    return {"email": row["email"], "name": row["name"] or row["email"], "person_id": row["id"]}


def group_ref(conn: sqlite3.Connection, group_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT id, name, slug, access FROM groups WHERE id = ?", (group_id,)).fetchone()
    return dict(row)
