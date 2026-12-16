"""A group's classes from Bookings (design §11.4, iteration 0.8).

Behind StudioHub a group can show some of Bookings' class types in its Events tab, the Next live
session banner and reminders. Every 15 minutes Groups asks Bookings, through the hub, for the next
six weeks of classes (`classes.upcoming`), and brings each class of the group's types in as an
event (`source = bookings`, keyed by Bookings' session id):

- a new class appears;
- a class Bookings has moved moves here, and its reminders are sent again for the new time;
- a class that's gone from Bookings' timetable (cancelled) is marked cancelled here.

Bookings stays the place classes are booked: an event from Bookings links to booking it, and
"I'm going" here is only for the group. On an install of its own there's no hub, so nothing is
brought in.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from typing import Any

from . import clock, tenancy
from .config import Place, Settings
from .db import connect, now, transaction
from .hubask import AskError, ask
from .ids import new_id
from .worker import JOBS, Job

log = logging.getLogger("groups.bookings")

DAYS = 42
"""How far ahead classes are brought in."""

# Tests replace this: (question, body) -> answer.
asker: Any = None


def _ask(settings: Settings, where: Place, question: str, body: dict[str, Any]) -> dict[str, Any]:
    if asker is not None:
        result: dict[str, Any] = asker(question, body)
        return result
    return ask(settings, where, "bookings", question, body)


def class_types(settings: Settings, where: Place) -> list[dict[str, str]]:
    """Bookings' class types, for a group's settings. Empty on an install of its own."""
    if not settings.hub and asker is None:
        return []
    try:
        reply = _ask(settings, where, "classes.types", {})
    except AskError:
        return []
    return [{"id": str(t["id"]), "title": str(t.get("title", ""))} for t in reply.get("types", []) if t.get("id")]


def _upcoming(settings: Settings, where: Place) -> list[dict[str, Any]]:
    reply = _ask(settings, where, "classes.upcoming", {"start": datetime.now(UTC).date().isoformat(), "days": DAYS})
    sessions: list[dict[str, Any]] = []
    for day in reply.get("days", {}).values():
        sessions.extend(s for s in day if isinstance(s, dict) and s.get("id"))
    return sessions


def sync(conn: sqlite3.Connection, sessions: list[dict[str, Any]]) -> dict[str, int]:
    """Bring Bookings' classes into every group that wants them. Returns what changed."""
    counts = {"added": 0, "moved": 0, "cancelled": 0}
    groups = conn.execute(
        "SELECT id, bookings_types FROM groups WHERE deleted_at IS NULL AND bookings_types != '[]'"
    ).fetchall()
    moment = clock.utc_in()
    with transaction(conn):
        for group in groups:
            wanted = set(json.loads(group["bookings_types"]))
            seen: set[str] = set()
            for s in sessions:
                if str(s.get("type_id", "")) not in wanted:
                    continue
                seen.add(str(s["id"]))
                place = " · ".join(x for x in (s.get("room") or "", f"with {s['with']}" if s.get("with") else "") if x)
                existing = conn.execute(
                    "SELECT * FROM group_events WHERE group_id = ? AND source = 'bookings' AND external_id = ?",
                    (group["id"], str(s["id"])),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO group_events (id, group_id, source, external_id, title, description, starts_at,"
                        " ends_at, location, created_at, updated_at) VALUES (?, ?, 'bookings', ?, ?, ?, ?, ?, ?, ?, ?)",
                        (new_id("group_event"), group["id"], str(s["id"]), str(s.get("title", ""))[:120],
                         str(s.get("description") or "")[:4000], s["start_utc"], s["end_utc"], place[:200], now(), now()),
                    )  # fmt: skip
                    counts["added"] += 1
                    continue
                moved = existing["starts_at"] != s["start_utc"] or existing["ends_at"] != s["end_utc"]
                if (
                    moved
                    or existing["cancelled_at"]
                    or existing["title"] != s.get("title")
                    or existing["location"] != place
                ):
                    conn.execute(
                        "UPDATE group_events SET title = ?, starts_at = ?, ends_at = ?, location = ?, cancelled_at = NULL,"
                        " reminded_24 = CASE WHEN ? THEN 0 ELSE reminded_24 END,"
                        " reminded_1 = CASE WHEN ? THEN 0 ELSE reminded_1 END, updated_at = ? WHERE id = ?",
                        (str(s.get("title", ""))[:120], s["start_utc"], s["end_utc"], place[:200], int(moved),
                         int(moved), now(), existing["id"]),
                    )  # fmt: skip
                    counts["moved"] += int(moved)
            # Upcoming classes no longer in Bookings' timetable were cancelled (or their type was
            # taken off the group).
            for gone in conn.execute(
                "SELECT id, external_id FROM group_events WHERE group_id = ? AND source = 'bookings'"
                " AND cancelled_at IS NULL AND starts_at > ?",
                (group["id"], moment),
            ).fetchall():
                if gone["external_id"] not in seen:
                    conn.execute("UPDATE group_events SET cancelled_at = ?, updated_at = ? WHERE id = ?",
                                 (now(), now(), gone["id"]))  # fmt: skip
                    counts["cancelled"] += 1
    return counts


def run(settings: Settings) -> None:
    """Every 15 minutes, behind StudioHub: each account's groups' classes from Bookings."""
    if not settings.hub and asker is None:
        return
    for where, _ in tenancy.each_account(settings):
        conn = connect(where.database_path)
        try:
            wants = conn.execute(
                "SELECT 1 FROM groups WHERE deleted_at IS NULL AND bookings_types != '[]' LIMIT 1"
            ).fetchone()
            if wants:
                sync(conn, _upcoming(settings, where))
        except AskError as exc:
            log.info("Couldn't ask Bookings for %s's classes: %s", where.account_id, exc)
        except Exception:
            log.exception("Bringing in classes failed for %s", where.account_id)
        finally:
            conn.close()


JOBS.append(Job("bookings", 900, run))
