"""Getting into a group and out of it, and hosts looking after people (design §6.4, §7.1).

- Public, open: **Join** (or write something: posting.py).
- Public with approval, and private: **Request to join**, which a host approves; or an **invite**
  by email with a link that works for 14 days.
- Paid: through Members (members_link.py).
- Leaving keeps their posts under their name.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from typing import Annotated

from fastapi import Form
from fastapi.responses import RedirectResponse, Response

from .. import access, clock, mailout, membership, notify
from ..db import now, transaction
from ..errors import ProblemError
from ..ids import new_id
from . import C, Csrf, Ctx, routes, throttled
from .pages import open_group
from .posting import _refuse, log_action

INVITE_DAYS = 14


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def apply_waiting_invites(conn: sqlite3.Connection, person: sqlite3.Row) -> None:
    """People added by staff or an automation before they'd signed in: in now. Call inside a
    transaction."""
    for inv in conn.execute(
        "SELECT * FROM invites WHERE email = ? AND auto = 1 AND accepted_at IS NULL AND expires_at > ?",
        (person["email"], now()),
    ).fetchall():
        group = conn.execute("SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (inv["group_id"],)).fetchone()
        current = membership.of(conn, inv["group_id"], person["id"])
        if group is not None and (current is None or current["status"] not in ("banned",)):
            membership.join(conn, group, person["id"], "manual")
        conn.execute(
            "UPDATE invites SET accepted_at = ?, accepted_by = ? WHERE id = ?", (now(), person["id"], inv["id"])
        )


@routes.post("/{slug}/join")
def join(ctx: C, slug: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(f"/{slug}"), 303)
    person = ctx.change(csrf)
    reason = access.why(ctx.viewer, "join", group)
    if access.code(reason) == "approval":
        return request_to_join(ctx, slug, csrf)
    if access.code(reason) == "member":
        return ctx.go(f"/{slug}")
    if reason:
        return _refuse(ctx, group, reason, f"/{slug}")
    with transaction(ctx.conn):
        membership.join(ctx.conn, group, person["id"], "join")
    return ctx.go(f"/{slug}?joined=1")


@routes.post("/{slug}/request")
def request_to_join(ctx: C, slug: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(f"/{slug}"), 303)
    person = ctx.change(csrf)
    reason = access.why(ctx.viewer, "request", group)
    if access.code(reason) in ("member", "pending"):
        return ctx.go(f"/{slug}")
    if access.code(reason) == "open":
        return join(ctx, slug, csrf)
    if reason:
        return _refuse(ctx, group, reason, f"/{slug}")
    with transaction(ctx.conn):
        membership.request(ctx.conn, group, person["id"])
        notify.to_hosts(ctx.conn, group, "request", {"actor": membership.shown_name(person, None),
                                                     "group": group["name"], "slug": group["slug"]})  # fmt: skip
    return ctx.go(f"/{slug}")


@routes.post("/{slug}/leave")
def leave(ctx: C, slug: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    with transaction(ctx.conn):
        if ctx.viewer.status(group["id"]) == "pending":
            ctx.conn.execute(
                "DELETE FROM memberships WHERE group_id = ? AND person_id = ? AND status = 'pending'",
                (group["id"], person["id"]),
            )
        else:
            membership.end(ctx.conn, group, person["id"], "left")
    hidden = group["visibility"] == "hidden"
    return ctx.go("/" if hidden else f"/{slug}")


@routes.post("/{slug}/notify")
def notify_level(ctx: C, slug: str, csrf: Csrf, level: Annotated[str, Form()]) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    if level not in ("all", "highlights", "off"):
        raise ProblemError(422, "bad-level", "Choose All posts, Highlights or Off")
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE memberships SET notify_level = ?, updated_at = ? WHERE group_id = ? AND person_id = ?",
            (level, now(), group["id"], person["id"]),
        )
    return ctx.go(f"/{slug}/about#notifications")


# ------------------------------------------------------------------------------------------
# Invitations


@routes.get("/{slug}/invite")
def invite_page(ctx: C, slug: str) -> Response:
    group = open_group(ctx, slug)
    ctx.need()
    if not ctx.viewer.is_host(group["id"]) and group["access"] != "public":
        raise ProblemError(403, "hosts", "Only hosts can invite people to this group")
    return ctx.page("invite.html", group=group, link=f"{ctx.url}/{slug}", sent=ctx.request.query_params.get("sent"))


@routes.post("/{slug}/invite")
def invite(ctx: C, slug: str, csrf: Csrf, emails: Annotated[str, Form(max_length=5000)]) -> Response:
    """Hosts invite by email; each gets a link that joins them (it works for 14 days)."""
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    if not ctx.viewer.is_host(group["id"]):
        raise ProblemError(403, "hosts", "Only hosts can send invitations")
    wanted = sorted({e.strip().lower() for e in emails.replace(",", "\n").split() if "@" in e})[:50]
    if throttled(ctx.conn, f"invite:{person['id']}", 200, 60 * 24):
        raise ProblemError(429, "slow-down", "That's a lot of invitations for one day")
    with transaction(ctx.conn):
        for email in wanted:
            token = secrets.token_urlsafe(24)
            ctx.conn.execute(
                "INSERT INTO invites (id, group_id, email, token_hash, created_by, created_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_id("invite"), group["id"], email, _hash(token), person["id"], now(),
                 clock.utc_in(days=INVITE_DAYS)),
            )  # fmt: skip
            who = membership.shown_name(person, None)
            mailout.queue(
                ctx.conn, email, f"{who} invited you to {group['name']}",
                f"Hello,\n\n{who} invited you to join {group['name']}, a group at {ctx.business}.\n\n"
                f"Join here:\n{ctx.url}/invite/{token}\n\nThe link works for {INVITE_DAYS} days.\n\n{ctx.business}\n",
            )  # fmt: skip
    return ctx.go(f"/{slug}/invite?sent={len(wanted)}")


@routes.get("/invite/{token}")
def invitation(ctx: C, token: str) -> Response:
    inv = ctx.conn.execute(
        "SELECT * FROM invites WHERE token_hash = ? AND accepted_at IS NULL AND expires_at > ?", (_hash(token), now())
    ).fetchone()
    group = (
        ctx.conn.execute("SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (inv["group_id"],)).fetchone()
        if inv
        else None
    )
    if group is None:
        raise ProblemError(404, "not-found", "That invitation has expired or been used", "Ask for a new one.")
    if ctx.person is None:
        return ctx.page("invited.html", group=group, token=token)
    return ctx.page("invited.html", group=group, token=token)


@routes.post("/invite/{token}")
def accept(ctx: C, token: str, csrf: Csrf) -> Response:
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(f"/invite/{token}"), 303)
    person = ctx.change(csrf)
    with transaction(ctx.conn):
        inv = ctx.conn.execute(
            "SELECT * FROM invites WHERE token_hash = ? AND accepted_at IS NULL AND expires_at > ?",
            (_hash(token), now()),
        ).fetchone()
        group = (
            ctx.conn.execute("SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (inv["group_id"],)).fetchone()
            if inv
            else None
        )
        if group is None:
            raise ProblemError(404, "not-found", "That invitation has expired or been used", "Ask for a new one.")
        if not ctx.viewer.old_enough(group):
            from .signin import confirm_url

            return RedirectResponse(confirm_url(ctx, f"/invite/{token}", bool(group["adult_only"])), 303)
        membership.join(ctx.conn, group, person["id"], "invite")
        ctx.conn.execute(
            "UPDATE invites SET accepted_at = ?, accepted_by = ? WHERE id = ?", (now(), person["id"], inv["id"])
        )
    return ctx.go(f"/{group['slug']}")


# ------------------------------------------------------------------------------------------
# Hosts looking after people (People tab)


def _host(ctx: Ctx, slug: str, csrf: str, moderator_ok: bool = False) -> tuple[sqlite3.Row, sqlite3.Row]:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    allowed = ctx.viewer.is_moderator(group["id"]) if moderator_ok else ctx.viewer.is_host(group["id"])
    if not allowed:
        raise ProblemError(403, "hosts", "Only the group's hosts can do that")
    return group, person


@routes.post("/{slug}/people/{person_id}")
def manage_person(
    ctx: C, slug: str, person_id: str, csrf: Csrf, action: Annotated[str, Form()],
    days: Annotated[int, Form(ge=0, le=365)] = 0,
) -> Response:  # fmt: skip
    """approve, decline, host, moderator, member, mute, unmute, remove, ban, unban."""
    group, me = _host(ctx, slug, csrf, moderator_ok=action in ("approve", "decline", "mute", "unmute", "remove", "ban"))
    if person_id == me["id"] and action not in ("member",):
        raise ProblemError(409, "yourself", "You can't do that to yourself")
    target = membership.person(ctx.conn, person_id)
    if target is None:
        raise ProblemError(404, "not-found", "No such person")
    current = membership.of(ctx.conn, group["id"], person_id)
    if current is not None and current["role"] == "host" and not ctx.viewer.is_host(group["id"]):
        raise ProblemError(403, "hosts", "Moderators can't act on hosts")
    with transaction(ctx.conn):
        if action == "approve":
            if current is None or current["status"] != "pending":
                raise ProblemError(409, "not-waiting", "They aren't waiting to join")
            membership.join(ctx.conn, group, person_id, "request")
        elif action == "decline":
            ctx.conn.execute(
                "DELETE FROM memberships WHERE group_id = ? AND person_id = ? AND status = 'pending'",
                (group["id"], person_id),
            )
        elif action in ("host", "moderator", "member"):
            membership.set_role(ctx.conn, group, person_id, action)
        elif action == "mute":
            membership.mute(ctx.conn, group, person_id, clock.utc_in(days=days) if days else None)
        elif action == "unmute":
            membership.mute(ctx.conn, group, person_id, None)
        elif action in ("remove", "ban"):
            membership.end(ctx.conn, group, person_id, "removed" if action == "remove" else "banned")
        elif action == "unban":
            ctx.conn.execute(
                "DELETE FROM memberships WHERE group_id = ? AND person_id = ? AND status = 'banned'",
                (group["id"], person_id),
            )
        else:
            raise ProblemError(422, "bad-action", "That isn't something hosts can do")
        detail = f"{days} days" if action == "mute" and days else ""
        log_action(ctx, group, action, "person", person_id, detail)
    back = "/queue" if action in ("approve", "decline") else "/people"
    return ctx.go(f"/{slug}{back}")
