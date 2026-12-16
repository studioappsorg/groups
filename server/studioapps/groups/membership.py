"""People in groups: joining by every route, leaving, roles and statuses (design §5, §7.1).

A person here is a customer of the business (studioapps.customers): Groups keeps their profile
(`people`) and their memberships. Every join and every leaving is told to other apps as
`group.joined` / `group.left`, in the same transaction.
"""

from __future__ import annotations

import sqlite3
from typing import Literal

from . import events
from .db import now
from .errors import ProblemError

Source = Literal["join", "post", "invite", "members", "manual", "request"]


def person(conn: sqlite3.Connection, person_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM people WHERE id = ? AND deleted_at IS NULL", (person_id,)
    ).fetchone()
    return row


def ensure_person(conn: sqlite3.Connection, customer_id: str, email: str, name: str = "") -> sqlite3.Row:
    """Groups' profile of a customer, made the first time they're seen. Call inside a transaction."""
    row = conn.execute("SELECT * FROM people WHERE id = ?", (customer_id,)).fetchone()
    if row is None:
        # Their email may already be here under an older id (an install that moved into a hub).
        conn.execute("DELETE FROM people WHERE email = ? AND id != ? AND deleted_at IS NOT NULL", (email, customer_id))
        conn.execute(
            "INSERT INTO people (id, email, name, created_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (email) DO UPDATE SET id = excluded.id",
            (customer_id, email, name.strip()[:80], now()),
        )
    elif row["deleted_at"]:  # they deleted their profile here, and have come back (a hub sign-in)
        conn.execute(
            "UPDATE people SET email = ?, name = ?, deleted_at = NULL WHERE id = ?",
            (email, name.strip()[:80], customer_id),
        )
    elif row["email"] != email or (name and not row["name"]):
        conn.execute(
            "UPDATE people SET email = ?, name = CASE WHEN name = '' THEN ? ELSE name END WHERE id = ?",
            (email, name.strip()[:80], customer_id),
        )
    found: sqlite3.Row = conn.execute("SELECT * FROM people WHERE id = ?", (customer_id,)).fetchone()
    return found


def of(conn: sqlite3.Connection, group_id: str, person_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM memberships WHERE group_id = ? AND person_id = ?", (group_id, person_id)
    ).fetchone()
    return row


def join(
    conn: sqlite3.Connection, group: sqlite3.Row, person_id: str, source: Source, *, notify: str | None = None,
    role: str = "member",
) -> sqlite3.Row:  # fmt: skip
    """Make them an active member (or back to one). Call inside a transaction.

    A banned person never joins this way. Someone joining by posting gets Highlights
    notifications rather than the group's default (design §7.1)."""
    current = of(conn, group["id"], person_id)
    if current is not None and current["status"] == "banned":
        raise ProblemError(403, "banned", "You can't join this group")
    level = notify or ("highlights" if source == "post" else group["default_notify"])
    if current is not None and current["status"] in ("active", "muted"):
        return current
    if current is None:
        conn.execute(
            "INSERT INTO memberships (group_id, person_id, role, status, source, notify_level, joined_at, updated_at)"
            " VALUES (?, ?, ?, 'active', ?, ?, ?, ?)",
            (group["id"], person_id, role, source, level, now(), now()),
        )
    else:
        conn.execute(
            "UPDATE memberships SET status = 'active', source = ?, notify_level = ?, joined_notice = 0,"
            " muted_until = NULL, joined_at = CASE WHEN status = 'pending' THEN ? ELSE joined_at END, updated_at = ?"
            " WHERE group_id = ? AND person_id = ?",
            (source, level, now(), now(), group["id"], person_id),
        )
    events.emit(
        conn, "group.joined",
        {"person": events.person_ref(conn, person_id), "group": events.group_ref(conn, group["id"]), "how": source},
        f"/groups/{group['id']}",
    )  # fmt: skip
    found = of(conn, group["id"], person_id)
    assert found is not None
    return found


def request(conn: sqlite3.Connection, group: sqlite3.Row, person_id: str) -> sqlite3.Row:
    """Ask to join a group a host approves people for. Call inside a transaction."""
    current = of(conn, group["id"], person_id)
    if current is not None and current["status"] == "banned":
        raise ProblemError(403, "banned", "You can't join this group")
    if current is not None and current["status"] in ("active", "muted", "pending"):
        return current
    if current is None:
        conn.execute(
            "INSERT INTO memberships (group_id, person_id, status, source, notify_level, joined_at, updated_at)"
            " VALUES (?, ?, 'pending', 'request', ?, ?, ?)",
            (group["id"], person_id, group["default_notify"], now(), now()),
        )
    else:
        conn.execute(
            "UPDATE memberships SET status = 'pending', source = 'request', updated_at = ?"
            " WHERE group_id = ? AND person_id = ?",
            (now(), group["id"], person_id),
        )
    found = of(conn, group["id"], person_id)
    assert found is not None
    return found


ENDINGS = {"left", "removed", "banned", "revoked"}


def end(conn: sqlite3.Connection, group: sqlite3.Row, person_id: str, status: str) -> bool:
    """They leave, are removed, banned, or lose access. Their posts stay (under their name, except
    for `revoked`: Deleted account). Call inside a transaction. True if they were in the group."""
    assert status in ENDINGS
    current = of(conn, group["id"], person_id)
    was_in = current is not None and current["status"] in ("active", "muted")
    if current is None:
        if status != "banned":
            return False
        conn.execute(
            "INSERT INTO memberships (group_id, person_id, status, source, joined_at, updated_at)"
            " VALUES (?, ?, 'banned', 'manual', ?, ?)",
            (group["id"], person_id, now(), now()),
        )
    else:
        conn.execute(
            "UPDATE memberships SET status = ?, role = CASE WHEN ? = 'left' THEN role ELSE 'member' END,"
            " updated_at = ? WHERE group_id = ? AND person_id = ?",
            (status, status, now(), group["id"], person_id),
        )
    if was_in:
        events.emit(
            conn, "group.left",
            {"person": events.person_ref(conn, person_id), "group": events.group_ref(conn, group["id"]), "how": status},
            f"/groups/{group['id']}",
        )  # fmt: skip
    return was_in


def set_role(conn: sqlite3.Connection, group: sqlite3.Row, person_id: str, role: str) -> None:
    current = of(conn, group["id"], person_id)
    if current is None or current["status"] not in ("active", "muted"):
        raise ProblemError(409, "not-a-member", "They aren't in this group")
    conn.execute(
        "UPDATE memberships SET role = ?, updated_at = ? WHERE group_id = ? AND person_id = ?",
        (role, now(), group["id"], person_id),
    )


def mute(conn: sqlite3.Connection, group: sqlite3.Row, person_id: str, until: str | None) -> None:
    """Muted people can read but not post or comment, until `until` (None: until unmuted)."""
    current = of(conn, group["id"], person_id)
    if current is None or current["status"] not in ("active", "muted"):
        raise ProblemError(409, "not-a-member", "They aren't in this group")
    if until is None and current["status"] == "muted":
        conn.execute(
            "UPDATE memberships SET status = 'active', muted_until = NULL, updated_at = ?"
            " WHERE group_id = ? AND person_id = ?",
            (now(), group["id"], person_id),
        )
        return
    conn.execute(
        "UPDATE memberships SET status = 'muted', muted_until = ?, updated_at = ? WHERE group_id = ? AND person_id = ?",
        (until, now(), group["id"], person_id),
    )


def shown_name(person_row: sqlite3.Row | None, membership_row: sqlite3.Row | None) -> str:
    """The name on someone's posts: theirs, unless their access was taken away or they deleted
    their account (design §11.2: Deleted account)."""
    if person_row is None or person_row["deleted_at"]:
        return "Deleted account"
    if membership_row is not None and membership_row["status"] == "revoked":
        return "Deleted account"
    return str(person_row["name"] or person_row["email"].split("@")[0])
