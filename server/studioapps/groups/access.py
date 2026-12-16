"""Who may do what: one function, `can(viewer, action, group)`, decides every read and write
(design §13). Pages, the API, search, notifications, RSS and the sitemap all ask it.

- A hidden group someone can't open doesn't exist for them: everything answers Not found.
- Guests read published posts in public groups only.
- Hosts (and the business's staff, who host every group) can do everything in a group.
- Paid groups open to whoever Members says has a linked product (members_link.py); that becomes a
  membership with source `members` before this is asked.

`why()` gives the reason a viewer can't do something, in words for the page ("Sign up to post").
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Literal

from .db import now

Action = Literal["see", "read", "post", "comment", "react", "join", "request", "moderate", "manage", "report"]

IN = ("active", "muted")
"""Membership statuses that count as being in the group."""


@dataclass(frozen=True)
class Viewer:
    """Who's looking: a guest (no person), or a signed-in customer, maybe one of the staff."""

    person: sqlite3.Row | None = None
    staff: bool = False
    """Their email is one of the business's staff: they host every group."""
    memberships: dict[str, sqlite3.Row] = field(default_factory=dict)
    """Their memberships, by group id."""

    @property
    def signed_in(self) -> bool:
        return self.person is not None

    @property
    def id(self) -> str:
        return str(self.person["id"]) if self.person is not None else ""

    def membership(self, group_id: str) -> sqlite3.Row | None:
        return self.memberships.get(group_id)

    def status(self, group_id: str) -> str:
        m = self.membership(group_id)
        return str(m["status"]) if m is not None else ""

    def is_member(self, group_id: str) -> bool:
        return self.status(group_id) in IN

    def is_host(self, group_id: str) -> bool:
        m = self.membership(group_id)
        return self.staff or (m is not None and m["status"] in IN and m["role"] == "host")

    def is_moderator(self, group_id: str) -> bool:
        m = self.membership(group_id)
        return self.is_host(group_id) or (m is not None and m["status"] in IN and m["role"] == "moderator")

    def banned(self, group_id: str) -> bool:
        return self.status(group_id) == "banned"

    def muted(self, group_id: str) -> bool:
        m = self.membership(group_id)
        if m is None:
            return False
        if m["status"] == "muted":
            return not m["muted_until"] or m["muted_until"] > now()
        return False

    def old_enough(self, group: sqlite3.Row) -> bool:
        """They've confirmed they're 16 or over (18 for an 18+ group), and accepted the terms."""
        if self.person is None or not self.person["terms_at"]:
            return False
        age = self.person["age_confirmed"]
        return age == "18" if group["adult_only"] else age in ("16", "18")


def viewer_for(conn: sqlite3.Connection, person: sqlite3.Row | None, staff: bool = False) -> Viewer:
    if person is None:
        return Viewer()
    rows = conn.execute("SELECT * FROM memberships WHERE person_id = ?", (person["id"],)).fetchall()
    return Viewer(person, staff, {r["group_id"]: r for r in rows})


def can(viewer: Viewer, action: Action, group: sqlite3.Row) -> bool:
    return why(viewer, action, group) == ""


def why(viewer: Viewer, action: Action, group: sqlite3.Row) -> str:
    """ "" when they may; otherwise a short reason (and the reason's code, before the colon)."""
    gid = group["id"]
    host = viewer.is_host(gid)
    member = viewer.is_member(gid)
    public = group["access"] == "public"

    if group["deleted_at"]:
        return "missing: Not found"
    if group["suspended_at"] and not viewer.staff:
        return "missing: Not found"  # suspended (design §10): only the business's staff see it
    if action == "see":
        if group["visibility"] == "visible" or host or member:
            return ""
        return "missing: Not found"
    if why(viewer, "see", group):
        return "missing: Not found"
    if host:
        return ""  # hosts and the staff can do everything in their group

    if action == "read":
        return "" if public or member else _locked(group)
    if action in ("moderate", "manage"):
        if action == "moderate" and viewer.is_moderator(gid):
            return ""
        return "hosts: Only the group's hosts can do that"

    # Everything else needs someone signed in.
    if not viewer.signed_in:
        return "sign-up: Sign up to take part"
    if viewer.banned(gid):
        return "banned: You can't take part in this group"
    if action == "report":
        return "" if public or member else _locked(group)
    if not viewer.old_enough(group):
        return "confirm: " + (
            "This group is for people 18 and over" if group["adult_only"] else "Confirm your age first"
        )

    if action == "react":
        return "" if public or member else _locked(group)
    if action in ("join", "request"):
        if member:
            return "member: You're already in this group"
        if viewer.status(gid) == "pending":
            return "pending: Your request is waiting for a host"
        if group["access"] == "paid":
            return "paid: This group comes with a course or membership"
        if action == "join":
            return "" if public and group["join_mode"] == "open" else "approval: A host approves new members"
        return "" if not (public and group["join_mode"] == "open") else "open: Anyone can join"

    # post / comment
    if viewer.muted(gid):
        return "muted: You've been muted in this group for now"
    if action == "post" and group["who_can_post"] == "hosts":
        return "hosts-only: Only hosts post here"
    if action == "comment" and group["who_can_comment"] == "nobody":
        return "no-comments: Comments are off in this group"
    if member:
        return ""
    if public and group["join_mode"] == "open":
        return ""  # posting joins them (design §7.1)
    if public:
        return "approval: Ask to join first; a host approves new members"
    return _locked(group)


def _locked(group: sqlite3.Row) -> str:
    if group["access"] == "paid":
        return "paid: This group comes with a course or membership"
    return "private: This group is private"


def code(reason: str) -> str:
    return reason.split(":", 1)[0] if reason else ""


def words(reason: str) -> str:
    return reason.split(":", 1)[1].strip() if ":" in reason else reason
