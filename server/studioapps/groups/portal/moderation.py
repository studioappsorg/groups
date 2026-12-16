"""The moderation queue (design §6.8): held posts and comments, reports and join requests, each
with Approve, Remove, Dismiss, Mute or Ban; and the group's moderation log."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any

from fastapi import Form
from fastapi.responses import Response

from .. import membership, notify, posts
from ..db import now, transaction
from ..errors import ProblemError
from . import C, Csrf, Ctx, routes
from .pages import group_page, open_group
from .posting import REASONS, log_action
from .views import Names, body_html


def _moderator(ctx: Ctx, slug: str) -> sqlite3.Row:
    group = open_group(ctx, slug)
    ctx.need()
    if not ctx.viewer.is_moderator(group["id"]):
        raise ProblemError(404, "not-found", "Page not found")
    return group


def _item(ctx: Ctx, names: Names, kind: str, row: sqlite3.Row, slug: str) -> dict[str, Any]:
    post_id = row["id"] if kind == "post" else row["post_id"]
    return {
        "kind": kind,
        "id": row["id"],
        "author": names(row["author_id"]),
        "author_id": row["author_id"],
        "html": body_html(row["body"]),
        "ago": ctx.ago(row["created_at"]),
        "path": f"/{slug}/posts/{post_id}" + ("" if kind == "post" else f"#{row['id']}"),
        "status": row["status"],
    }


@routes.get("/{slug}/queue")
def queue(ctx: C, slug: str) -> Response:
    group = _moderator(ctx, slug)
    gid = group["id"]
    names = Names(ctx, gid)
    held = [
        _item(ctx, names, "post", r, slug)
        for r in ctx.conn.execute(
            "SELECT * FROM posts WHERE group_id = ? AND status = 'held' ORDER BY created_at", (gid,)
        )
    ] + [
        _item(ctx, names, "comment", r, slug)
        for r in ctx.conn.execute(
            "SELECT c.* FROM comments c JOIN posts p ON p.id = c.post_id WHERE p.group_id = ? AND c.status = 'held'"
            " ORDER BY c.created_at",
            (gid,),
        )
    ]
    reports = []
    for r in ctx.conn.execute(
        "SELECT * FROM reports WHERE group_id = ? AND status = 'open' ORDER BY created_at", (gid,)
    ).fetchall():
        table = "posts" if r["target_type"] == "post" else "comments"
        target = ctx.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (r["target_id"],)).fetchone()
        if target is None:
            continue
        reports.append({
            "id": r["id"], "reason": REASONS.get(r["reason"], r["reason"]), "note": r["note"],
            "ago": ctx.ago(r["created_at"]), "escalated": bool(r["escalated"]),
            "item": _item(ctx, names, r["target_type"], target, slug),
        })  # fmt: skip
    requests = [
        names(r["person_id"]) | {"ago": ctx.ago(r["updated_at"])}
        for r in ctx.conn.execute(
            "SELECT * FROM memberships WHERE group_id = ? AND status = 'pending' ORDER BY updated_at", (gid,)
        )
    ]
    log = [
        dict(r) | {"ago": ctx.ago(r["created_at"])}
        for r in ctx.conn.execute(
            "SELECT * FROM mod_actions WHERE group_id = ? ORDER BY created_at DESC LIMIT 50", (gid,)
        )
    ]
    return group_page(ctx, group, "queue.html", "/queue", held=held, reports=reports, requests=requests, log=log)


@routes.post("/{slug}/queue/{kind}/{item_id}")
def decide(
    ctx: C, slug: str, kind: str, item_id: str, csrf: Csrf, action: Annotated[str, Form()],
    days: Annotated[int, Form(ge=0, le=365)] = 0,
) -> Response:  # fmt: skip
    """kind: post, comment or report. action: approve, remove, dismiss, mute, ban."""
    group = _moderator(ctx, slug)
    me = ctx.change(csrf)
    gid = group["id"]
    report: sqlite3.Row | None = None
    if kind == "report":
        report = ctx.conn.execute(
            "SELECT * FROM reports WHERE id = ? AND group_id = ? AND status = 'open'", (item_id, gid)
        ).fetchone()
        if report is None:
            raise ProblemError(404, "not-found", "That report has been dealt with")
        kind, item_id = report["target_type"], report["target_id"]
    if kind not in ("post", "comment"):
        raise ProblemError(404, "not-found", "Not found")
    if kind == "post":
        row = ctx.conn.execute("SELECT * FROM posts WHERE id = ? AND group_id = ?", (item_id, gid)).fetchone()
    else:
        row = ctx.conn.execute(
            "SELECT c.* FROM comments c JOIN posts p ON p.id = c.post_id WHERE c.id = ? AND p.group_id = ?",
            (item_id, gid),
        ).fetchone()
    if row is None:
        raise ProblemError(404, "not-found", "That has gone")
    with transaction(ctx.conn):
        if action == "approve":
            if row["status"] == "held":
                posts.publish(ctx.conn, kind, row, gid)
                fresh = ctx.conn.execute(
                    f"SELECT * FROM {'posts' if kind == 'post' else 'comments'} WHERE id = ?", (row["id"],)
                ).fetchone()
                author = membership.person(ctx.conn, row["author_id"])
                name = membership.shown_name(author, membership.of(ctx.conn, gid, row["author_id"]))
                if kind == "post":
                    notify.after_post(ctx.conn, group, fresh, name)
                else:
                    post = ctx.conn.execute("SELECT * FROM posts WHERE id = ?", (row["post_id"],)).fetchone()
                    notify.after_comment(ctx.conn, group, post, fresh, name)
            if report is not None:
                _close(ctx, report, "dismissed", me["id"])
        elif action == "remove":
            posts.remove(ctx.conn, kind, row, me["id"])
            if report is not None:
                _close(ctx, report, "removed", me["id"])
            ctx.conn.execute(
                "UPDATE reports SET status = 'removed', resolved_by = ?, resolved_at = ?"
                " WHERE target_type = ? AND target_id = ? AND status = 'open'",
                (me["id"], now(), kind, row["id"]),
            )
        elif action == "dismiss":
            if report is None:
                raise ProblemError(422, "bad-action", "Only reports can be dismissed")
            _close(ctx, report, "dismissed", me["id"])
        elif action in ("mute", "ban"):
            if row["author_id"] == me["id"]:
                raise ProblemError(409, "yourself", "You can't do that to yourself")
            posts.remove(ctx.conn, kind, row, me["id"])
            if action == "mute":
                from ..clock import utc_in

                current = membership.of(ctx.conn, gid, row["author_id"])
                if current is not None and current["status"] in ("active", "muted"):
                    membership.mute(ctx.conn, group, row["author_id"], utc_in(days=days or 7))
            else:
                membership.end(ctx.conn, group, row["author_id"], "banned")
            if report is not None:
                _close(ctx, report, "removed", me["id"])
            log_action(ctx, group, action, "person", row["author_id"], f"{days or 7} days" if action == "mute" else "")
        else:
            raise ProblemError(422, "bad-action", "That isn't something hosts can do")
        log_action(ctx, group, {"approve": "approved", "remove": "removed", "dismiss": "dismissed report"}.get(
            action, "removed"), kind, row["id"], json.dumps({"report": report["id"]}) if report is not None else "")  # fmt: skip
    return ctx.go(f"/{slug}/queue")


def _close(ctx: Ctx, report: sqlite3.Row, status: str, by: str) -> None:
    ctx.conn.execute(
        "UPDATE reports SET status = ?, resolved_by = ?, resolved_at = ? WHERE id = ?",
        (status, by, now(), report["id"]),
    )
