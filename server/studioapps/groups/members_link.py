"""Paid groups: Members decides who's in them (design §11.2, §13).

A paid group lists the Members products that open it: any one of them, paid or free, a course, a
membership or a promotional pack. When a signed-in person opens the group, Groups asks Members
whether they have one:

- **On its own install** with the Members address and an API key (Settings > Members), through
  Members' own API (`GET /api/v1/members?q=<email>&product=<id>`).
- **Behind StudioHub** through the hub (`ask members access.check`), which needs no settings.

A yes makes them a member (source `members`) and is trusted for 10 minutes. A nightly check asks
again for everyone in a paid group: someone who no longer has access becomes `revoked`, and their
posts show as Deleted account until access comes back. If Members can't be reached, people already
in keep reading for up to 24 hours on their last yes; nobody new gets in on a failed check.

Automations never decide paid access: a paused automation quietly ignores events.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import urllib.parse
import urllib.request
from typing import Annotated, Any

from pydantic import Field

from . import access, clock, membership, tenancy
from .api.settings import get_section
from .config import Place, Settings
from .db import connect, now, transaction
from .schemas import Strict
from .worker import JOBS, Job

log = logging.getLogger("groups.members")

FRESH_MINUTES = 10
GRACE_HOURS = 24


class MembersSettings(Strict):
    url: Annotated[str, Field(max_length=300, pattern=r"^(https?://\S+)?$")] = ""
    """Members' address, e.g. https://studio.example.com/members (on its own install)."""
    api_key: Annotated[str, Field(max_length=200)] = ""
    """A Members API key with read access."""

    @property
    def configured(self) -> bool:
        return bool(self.url and self.api_key)


def settings_of(conn: sqlite3.Connection) -> MembersSettings:
    result: MembersSettings = get_section(conn, "members", MembersSettings)
    return result


def available(conn: sqlite3.Connection, settings: Settings) -> bool:
    """Whether paid groups can work here: behind StudioHub, or with Members set up."""
    return settings.hub or settings_of(conn).configured


class Unreachable(Exception):
    pass


# Tests replace this: (settings, where, email, product id) -> has access.
asker: Any = None


def has_access(conn: sqlite3.Connection, settings: Settings, where: Place, email: str, product_id: str) -> bool:
    """Members' answer. Raises Unreachable when it can't be asked."""
    if asker is not None:
        return bool(asker(settings, where, email, product_id))
    if settings.hub:
        return _through_hub(settings, where, email, product_id)
    own = settings_of(conn)
    if not own.configured:
        raise Unreachable("Members isn't set up")
    query = urllib.parse.urlencode({"q": email, "product": product_id, "limit": 5})
    request = urllib.request.Request(
        f"{own.url.rstrip('/')}/api/v1/members?{query}",
        headers={"Authorization": f"Bearer {own.api_key}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:  # an address the owner typed
            data = json.loads(response.read() or b"{}")
    except (OSError, ValueError) as exc:
        raise Unreachable(str(exc)[:200]) from exc
    return any(str(m.get("email", "")).lower() == email.lower() for m in data.get("data", []))


def _through_hub(settings: Settings, where: Place, email: str, product_id: str) -> bool:
    from .hubask import AskError, ask

    try:
        reply = ask(settings, where, "members", "access.check", {"email": email, "product": product_id})
    except AskError as exc:
        if exc.status in (404, 422):
            return False  # no such member or product
        raise Unreachable(str(exc)) from exc
    return bool(reply.get("has_access"))


def _products(conn: sqlite3.Connection, group_id: str) -> list[str]:
    return [
        r["product_id"] for r in conn.execute("SELECT product_id FROM group_products WHERE group_id = ?", (group_id,))
    ]


def resolve(
    conn: sqlite3.Connection, where: Place, settings: Settings, group: sqlite3.Row, person: sqlite3.Row
) -> bool:
    """Whether they're in this paid group now, asking Members if the last answer is old. Makes,
    restores or revokes their membership to match. True when something changed or they're in."""
    current = membership.of(conn, group["id"], person["id"])
    if current is not None and current["status"] == "banned":
        return False
    in_now = current is not None and current["status"] in access.IN
    if in_now and current is not None and current["source"] != "members":
        return True  # a host added them by hand
    if in_now and current is not None and (current["access_checked_at"] or "") > clock.utc_in(minutes=-FRESH_MINUTES):
        return True
    products = _products(conn, group["id"])
    if not products:
        return in_now
    try:
        yes = any(has_access(conn, settings, where, person["email"], p) for p in products)
    except Unreachable as exc:
        log.warning("Couldn't ask Members about %s: %s", group["slug"], exc)
        grace = clock.utc_in(hours=-GRACE_HOURS)
        return in_now and current is not None and (current["access_checked_at"] or "") > grace
    with transaction(conn):
        if yes:
            if not in_now:
                membership.join(conn, group, person["id"], "members")
            conn.execute(
                "UPDATE memberships SET access_checked_at = ? WHERE group_id = ? AND person_id = ?",
                (now(), group["id"], person["id"]),
            )
            return True
        if in_now:
            membership.end(conn, group, person["id"], "revoked")
            return True
    return False


def recheck(settings: Settings, where: Place, conn: sqlite3.Connection) -> int:
    """Everyone in a paid group by Members' say-so, asked again. Returns how many lost access."""
    lost = 0
    rows = conn.execute(
        "SELECT m.*, g.id AS gid FROM memberships m JOIN groups g ON g.id = m.group_id"
        " WHERE g.access = 'paid' AND g.deleted_at IS NULL AND m.source = 'members' AND m.status IN ('active', 'muted')"
    ).fetchall()
    for r in rows:
        group = conn.execute("SELECT * FROM groups WHERE id = ?", (r["gid"],)).fetchone()
        person = membership.person(conn, r["person_id"])
        if person is None:
            continue
        products = _products(conn, group["id"])
        try:
            yes = any(has_access(conn, settings, where, person["email"], p) for p in products) if products else False
        except Unreachable:
            continue  # their last yes stands until Members answers
        with transaction(conn):
            if yes:
                conn.execute(
                    "UPDATE memberships SET access_checked_at = ? WHERE group_id = ? AND person_id = ?",
                    (now(), group["id"], person["id"]),
                )
            else:
                membership.end(conn, group, person["id"], "revoked")
                lost += 1
    return lost


def run(settings: Settings) -> None:
    """Nightly (in the account's time zone, after 2am): every paid membership checked again."""
    for where, _ in tenancy.each_account(settings):
        conn = connect(where.database_path)
        try:
            local = clock.local_now(conn)
            day = local.date().isoformat()
            done = conn.execute("SELECT value FROM settings WHERE key = 'members_recheck'").fetchone()
            if local.hour < 2 or (done is not None and json.loads(done["value"]) == day):
                continue
            recheck(settings, where, conn)
            with transaction(conn):
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES ('members_recheck', ?, ?)"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (json.dumps(day), now()),
                )
        except Exception:
            log.exception("Checking paid groups failed for %s", where.account_id)
        finally:
            conn.close()


JOBS.append(Job("members-recheck", 600, run))


# ------------------------------------------------------------------------------------------
# Link a lesson (iteration 0.10)

# Tests replace this: () -> lessons.
lesson_asker: Any = None


def lessons(settings: Settings, where: Place) -> list[dict[str, str]]:
    """Members' published lessons, for "Link a lesson" in a post: [{id, title, course, url}].
    Only behind StudioHub (Members' `lessons.find`); empty if Members can't be asked."""
    if lesson_asker is not None:
        found: list[dict[str, str]] = lesson_asker()
        return found
    if not settings.hub:
        return []
    from .hubask import AskError, ask

    try:
        reply = ask(settings, where, "members", "lessons.find", {"limit": 50})
    except AskError:
        return []
    return [
        {k: str(x.get(k, "")) for k in ("id", "title", "course", "url")}
        for x in reply.get("lessons", [])
        if isinstance(x, dict) and x.get("id") and str(x.get("url", "")).startswith(("https://", "http://"))
    ]
