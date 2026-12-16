"""What StudioHub's automations can ask Groups to do (contract 2 actions, design §11.6).

groups.add_person      adds a customer to a private group (e.g. a welcome automation)
groups.remove_person   takes them out

Private groups only. Paid groups never depend on these: their access always comes from Members
(`members.check_access`), because a paused automation quietly ignores events (design §13).
Someone the group hasn't seen yet is added the first time they sign in.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import BaseModel, EmailStr, Field

from . import community, membership
from .auth import Principal
from .clock import utc_in
from .config import Place
from .db import now
from .errors import ProblemError
from .ids import new_id
from .schemas import Strict


class Which(Strict):
    email: EmailStr
    group: Annotated[str, Field(min_length=1, max_length=100)]
    """The group's id or address (slug)."""


def _private_group(conn: sqlite3.Connection, which: str) -> sqlite3.Row:
    row = community.find(conn, which)
    if row is None:
        raise ProblemError(422, "no-group", "There's no such group", which)
    if row["access"] != "private":
        raise ProblemError(
            422, "not-private", "Automations only add people to private groups",
            "Public groups are open to everyone, and paid groups follow Members.",
        )  # fmt: skip
    return row


def _person(conn: sqlite3.Connection, email: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM people WHERE email = ? AND deleted_at IS NULL", (email.lower(),)
    ).fetchone()
    return row


def add(conn: sqlite3.Connection, where: Place, who: Principal, given: Which) -> dict[str, Any]:
    group = _private_group(conn, given.group)
    email = str(given.email).lower()
    found = _person(conn, email)
    if found is None:
        exists = conn.execute(
            "SELECT 1 FROM invites WHERE group_id = ? AND email = ? AND auto = 1 AND accepted_at IS NULL",
            (group["id"], email),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO invites (id, group_id, email, auto, created_by, created_at, expires_at)"
                " VALUES (?, ?, ?, 1, ?, ?, ?)",
                (new_id("invite"), group["id"], email, who.name, now(), utc_in(days=365)),
            )
        return {"added": False, "waiting": True}
    current = membership.of(conn, group["id"], found["id"])
    if current is not None and current["status"] in ("active", "muted"):
        return {"added": False, "waiting": False}
    if current is not None and current["status"] == "banned":
        raise ProblemError(422, "banned", "They're banned from this group")
    membership.join(conn, group, found["id"], "manual")
    return {"added": True, "waiting": False}


def remove(conn: sqlite3.Connection, where: Place, who: Principal, given: Which) -> dict[str, Any]:
    group = _private_group(conn, given.group)
    email = str(given.email).lower()
    conn.execute(
        "DELETE FROM invites WHERE group_id = ? AND email = ? AND auto = 1 AND accepted_at IS NULL",
        (group["id"], email),
    )
    found = _person(conn, email)
    removed = found is not None and membership.end(conn, group, found["id"], "removed")
    return {"removed": removed}


ACTIONS: dict[str, tuple[type[BaseModel], Callable[..., dict[str, Any]]]] = {
    "groups.add_person": (Which, add),
    "groups.remove_person": (Which, remove),
}

_WHICH: dict[str, Any] = {
    "email": {"type": "string", "format": "email"},
    "group": {"type": "string", "maxLength": 100},
}


def _declare(action: str, name: str, returns: list[str]) -> dict[str, Any]:
    schema = {"type": "object", "required": ["email", "group"], "additionalProperties": False, "properties": _WHICH}
    return {"id": action, "name": name, "input": schema, "returns": returns}


MANIFEST_ACTIONS: list[dict[str, Any]] = [
    _declare("groups.add_person", "Add someone to a private group", ["added", "waiting"]),
    _declare("groups.remove_person", "Remove someone from a private group", ["removed"]),
]
