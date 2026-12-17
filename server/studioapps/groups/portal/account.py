"""A customer's own page: their name and picture, emails, groups, password, and their data
(design §9, §10: download everything, or delete the account)."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import File, Form, UploadFile
from fastapi.responses import JSONResponse, Response

from studioapps import customers

from .. import access, media, membership, notify
from ..db import now, transaction
from ..errors import ProblemError
from . import COOKIE, C, Csrf, Ctx, looks, routes
from .views import my_groups

EMAILS = [
    ("replies", "Replies to my posts and comments"),
    ("mentions", "When someone mentions me"),
    ("announcements", "Hosts' announcements"),
    ("events", "Event reminders"),
    ("digest", "A digest of new posts"),
]


def _page(ctx: Ctx, status: int = 200, **data: Any) -> Response:
    person = ctx.need()
    off = notify.emails_off(ctx.conn, person["id"])
    levels = {
        r["group_id"]: r["notify_level"]
        for r in ctx.conn.execute("SELECT group_id, notify_level FROM memberships WHERE person_id = ?", (person["id"],))
    }
    has_password = False
    if not ctx.settings.hub:
        found = customers.get(ctx.conn, person["id"])
        has_password = bool(found and found.has_password)
    return ctx.page(
        "account.html", status, emails=[(k, label, k not in off) for k, label in EMAILS], groups=my_groups(ctx),
        levels=levels, has_password=has_password, own_signin=not ctx.settings.hub, looks=looks,
        mine=looks.chosen(person["look"]), **data,
    )  # fmt: skip


@routes.get("/account")
def account(ctx: C) -> Response:
    return _page(ctx, saved=ctx.request.query_params.get("saved", ""))


@routes.post("/account/profile")
def profile(
    ctx: C, csrf: Csrf, name: Annotated[str, Form(max_length=80)], digest: Annotated[str, Form()] = "weekly"
) -> Response:
    person = ctx.change(csrf)
    if digest not in ("daily", "weekly", "off"):
        digest = "weekly"
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE people SET name = ?, digest = ? WHERE id = ?", (" ".join(name.split())[:80], digest, person["id"])
        )
    return ctx.go("/account?saved=profile")


@routes.post("/account/picture")
async def picture(ctx: C, csrf: Annotated[str, Form()], file: Annotated[UploadFile, File()]) -> Response:
    person = ctx.change(csrf)
    data = await file.read(media.MAX_PICTURE + 1)
    with transaction(ctx.conn):
        old = media.get(ctx.conn, person["avatar_asset"]) if person["avatar_asset"] else None
        row = media.save_picture(
            ctx.conn, ctx.where, media.Upload(file.filename or "me", file.content_type or "", data), "person",
            person["id"], person["id"],
        )  # fmt: skip
        ctx.conn.execute("UPDATE people SET avatar_asset = ? WHERE id = ?", (row["id"], person["id"]))
        if old is not None:
            media.remove(ctx.conn, ctx.where, old)
    return ctx.go("/account?saved=picture")


@routes.post("/account/look")
def look(
    ctx: C,
    csrf: Csrf,
    look: Annotated[str, Form(max_length=80)] = "",
    mode: Annotated[str, Form(max_length=20)] = "",
    light: Annotated[str, Form(max_length=20)] = "",
    dark: Annotated[str, Form(max_length=20)] = "",
    accent: Annotated[str, Form(max_length=20)] = "",
    custom: Annotated[str, Form(max_length=20)] = "",
) -> Response:
    """Their own look for Groups (and Members): packed by look.js, or as a plain form."""
    person = ctx.change(csrf)
    if not look:
        chosen = custom.lstrip("#").lower() if accent == "custom" else accent
        look = f"{mode}.{light}.{dark}.{chosen}.{looks.stamp()}"
    if not looks.valid(look):
        raise ProblemError(422, "look", "That look isn't one of the choices")
    with transaction(ctx.conn):
        ctx.conn.execute("UPDATE people SET look = ? WHERE id = ?", (look, person["id"]))
    if ctx.request.headers.get("X-Requested-With") == "fetch":
        return Response(status_code=204)
    response = ctx.go("/account?saved=look")
    response.set_cookie(
        looks.COOKIE, look, max_age=31536000, path="/", samesite="lax", secure=ctx.request.url.scheme == "https"
    )
    return response


@routes.post("/account/emails")
def emails(ctx: C, csrf: Csrf, on: Annotated[list[str] | None, Form()] = None) -> Response:
    person = ctx.change(csrf)
    wanted = set(on or [])
    with transaction(ctx.conn):
        for kind, _label in EMAILS:
            notify.set_email(ctx.conn, person["id"], kind, kind in wanted)
    return ctx.go("/account?saved=emails")


@routes.post("/account/password")
def password(ctx: C, csrf: Csrf, new: Annotated[str, Form(max_length=200)]) -> Response:
    person = ctx.change(csrf)
    if ctx.settings.hub:
        raise ProblemError(409, "hub", "Change your password where you sign in")
    try:
        with transaction(ctx.conn):
            customers.set_password(ctx.conn, person["id"], new)
    except customers.CustomerProblem as exc:
        return _page(ctx, 422, error=str(exc))
    return ctx.go("/account?saved=password")


@routes.get("/account/data")
def download(ctx: C) -> Response:
    """Everything Groups keeps about them, as JSON (design §10)."""
    person = ctx.need()
    pid = person["id"]
    q = ctx.conn.execute
    data = {
        "profile": {
            k: person[k]
            for k in (
                "email",
                "name",
                "timezone",
                "look",
                "age_confirmed",
                "terms_at",
                "newsletter_at",
                "digest",
                "created_at",
            )
        },
        "groups": [
            dict(r)
            for r in q(
                "SELECT g.name, g.slug, m.role, m.status, m.source, m.notify_level, m.joined_at FROM memberships m"
                " JOIN groups g ON g.id = m.group_id WHERE m.person_id = ?",
                (pid,),
            )
        ],
        "posts": [
            dict(r)
            for r in q(
                "SELECT p.id, g.slug AS group_slug, p.body, p.status, p.created_at, p.edited_at FROM posts p"
                " JOIN groups g ON g.id = p.group_id WHERE p.author_id = ?",
                (pid,),
            )
        ],
        "comments": [
            dict(r)
            for r in q(
                "SELECT id, post_id, body, status, created_at, edited_at FROM comments WHERE author_id = ?", (pid,)
            )
        ],
        "likes": [
            dict(r) for r in q("SELECT target_type, target_id, created_at FROM reactions WHERE person_id = ?", (pid,))
        ],
        "reports": [
            dict(r)
            for r in q(
                "SELECT target_type, target_id, reason, note, created_at FROM reports WHERE reporter_id = ?", (pid,)
            )
        ],
        "emails_off": sorted(notify.emails_off(ctx.conn, pid)),
    }
    return JSONResponse(
        data, headers={"Content-Disposition": 'attachment; filename="my-groups-data.json"', "Cache-Control": "no-store"}
    )


@routes.post("/account/delete")
def delete(
    ctx: C, csrf: Csrf, posts: Annotated[str, Form()] = "anonymise", confirm: Annotated[str, Form()] = ""
) -> Response:
    """Their profile goes. Their posts and comments are kept as "Deleted account", or removed, as
    they choose (design §10)."""
    person = ctx.change(csrf)
    if confirm.strip().lower() != "delete":
        return _page(ctx, 422, error="Type DELETE to confirm.")
    from .. import posts as posting

    pid = person["id"]
    with transaction(ctx.conn):
        if posts == "remove":
            for row in ctx.conn.execute(
                "SELECT * FROM posts WHERE author_id = ? AND status != 'removed'", (pid,)
            ).fetchall():
                posting.remove(ctx.conn, "post", row, pid)
            for row in ctx.conn.execute(
                "SELECT * FROM comments WHERE author_id = ? AND status != 'removed'", (pid,)
            ).fetchall():
                posting.remove(ctx.conn, "comment", row, pid)
        for g in ctx.conn.execute(
            "SELECT g.* FROM memberships m JOIN groups g ON g.id = m.group_id WHERE m.person_id = ?"
            " AND m.status IN ('active', 'muted')",
            (pid,),
        ).fetchall():
            membership.end(ctx.conn, g, pid, "left")
        if person["avatar_asset"]:
            old = media.get(ctx.conn, person["avatar_asset"])
            if old is not None:
                media.remove(ctx.conn, ctx.where, old)
        anonymous = f"deleted+{pid.lower()}@invalid"
        ctx.conn.execute(
            "UPDATE people SET email = ?, name = '', avatar_asset = '', timezone = '', newsletter_at = NULL,"
            " deleted_at = ? WHERE id = ?",
            (anonymous, now(), pid),
        )
        ctx.conn.execute("DELETE FROM notifications WHERE person_id = ?", (pid,))
        ctx.conn.execute("DELETE FROM email_off WHERE person_id = ?", (pid,))
        ctx.conn.execute("DELETE FROM event_rsvps WHERE person_id = ?", (pid,))
        if not ctx.settings.hub:
            ctx.conn.execute("DELETE FROM customers WHERE id = ?", (pid,))  # their sign-in and sessions go too
    response = ctx.page(
        "message.html", title="Your account has been deleted", back="/",
        text="Your profile is gone" + (", and so are your posts." if posts == "remove" else
                                       ". Your posts now show as Deleted account."),
    )  # fmt: skip
    response.delete_cookie(COOKIE, path=ctx.base or "/")
    return response


_ = (access, json)
