"""The community's pages for reading: Discover, a group's tabs, a post, search, the bell,
pictures and files (design §6)."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import Request
from fastapi.responses import RedirectResponse, Response

from .. import access, community, media, members_link, membership, notify, storage
from ..db import now, transaction
from ..errors import ProblemError
from . import C, Ctx, routes
from .views import Names, event_view, feed, group_card, my_groups, post_view, upcoming

TABS = [("Feed", ""), ("Events", "/events"), ("People", "/people"), ("Files", "/files"), ("About", "/about")]


def open_group(ctx: Ctx, slug: str) -> sqlite3.Row:
    """The group, if this viewer may know it exists; otherwise Not found, never "Access denied"
    (design §4.2). A paid group checks with Members first (members_link.py)."""
    group = community.find(ctx.conn, slug)
    if group is None or group["slug"] != slug:
        raise ProblemError(404, "not-found", "Page not found", "There's nothing at this address.")
    if group["access"] == "paid" and ctx.person is not None:
        before = ctx.viewer.status(group["id"])
        members_link.resolve(ctx.conn, ctx.where, ctx.settings, group, ctx.person)
        if membership.of(ctx.conn, group["id"], ctx.person["id"]) is not None or before:
            ctx.reload_viewer()
    if not access.can(ctx.viewer, "see", group):
        raise ProblemError(404, "not-found", "Page not found", "There's nothing at this address.")
    return group


def group_page(ctx: Ctx, group: sqlite3.Row, template: str, tab: str, **data: Any) -> Response:
    """A group tab, or its listing card for someone who can't read it."""
    gid = group["id"]
    if not access.can(ctx.viewer, "read", group):
        return ctx.page(
            "locked.html", group=group, card=group_card(ctx, group), reason=access.why(ctx.viewer, "read", group),
            join=_join_state(ctx, group), rules=community.rules(ctx.conn, gid),
        )  # fmt: skip
    joined_notice = None
    m = ctx.viewer.membership(gid)
    if m is not None and m["source"] == "post" and not m["joined_notice"] and m["status"] in access.IN:
        joined_notice = group["name"]
    return ctx.page(
        template,
        group=group,
        card=group_card(ctx, group),
        tab=tab,
        tabs=TABS,
        rules=community.rules(ctx.conn, gid),
        upcoming=upcoming(ctx, group),
        mine=my_groups(ctx),
        join=_join_state(ctx, group),
        composer=_composer_state(ctx, group),
        joined_notice=joined_notice,
        host=ctx.viewer.is_host(gid),
        moderator=ctx.viewer.is_moderator(gid),
        waiting=_waiting(ctx, group),
        **data,
    )


def _waiting(ctx: Ctx, group: sqlite3.Row) -> int:
    """For hosts: held posts and comments, reports and join requests (the moderation queue)."""
    if not ctx.viewer.is_moderator(group["id"]):
        return 0
    gid = group["id"]
    q = ctx.conn.execute
    return int(
        q("SELECT COUNT(*) FROM posts WHERE group_id = ? AND status = 'held'", (gid,)).fetchone()[0]
        + q(
            "SELECT COUNT(*) FROM comments c JOIN posts p ON p.id = c.post_id WHERE p.group_id = ? AND c.status = 'held'",
            (gid,),
        ).fetchone()[0]
        + q("SELECT COUNT(*) FROM reports WHERE group_id = ? AND status = 'open'", (gid,)).fetchone()[0]
        + q("SELECT COUNT(*) FROM memberships WHERE group_id = ? AND status = 'pending'", (gid,)).fetchone()[0]
    )


def _join_state(ctx: Ctx, group: sqlite3.Row) -> dict[str, Any]:
    """What the group's main button says: Join, Request to join, Get access, Pending, or nothing."""
    gid = group["id"]
    if ctx.viewer.is_member(gid) or ctx.viewer.is_host(gid):
        return {"state": "member"}
    if ctx.person is None:
        return {"state": "guest", "paid": group["access"] == "paid"}
    status = ctx.viewer.status(gid)
    if status == "pending":
        return {"state": "pending"}
    if status == "banned":
        return {"state": "banned"}
    if group["access"] == "paid":
        return {"state": "paid", "url": group["course_url"]}
    if group["access"] == "public" and group["join_mode"] == "open":
        return {"state": "join"}
    return {"state": "request"}


def _composer_state(ctx: Ctx, group: sqlite3.Row) -> dict[str, Any]:
    reason = access.why(ctx.viewer, "post", group)
    return {"ok": not reason, "code": access.code(reason), "words": access.words(reason)}


# ------------------------------------------------------------------------------------------
# Discover


@routes.get("/")
def discover(ctx: C, q: str = "") -> Response:
    """Visible groups only, with search (design §6.7). Hidden groups appear only in Your groups."""
    rows = ctx.conn.execute(
        "SELECT * FROM groups WHERE deleted_at IS NULL AND suspended_at IS NULL AND visibility = 'visible' ORDER BY name COLLATE NOCASE"
    ).fetchall()
    words = q.strip().lower()
    cards = [
        group_card(ctx, r) for r in rows if not words or words in r["name"].lower() or words in r["description"].lower()
    ]
    return ctx.page("discover.html", cards=cards, q=q, mine=my_groups(ctx))


# ------------------------------------------------------------------------------------------
# Search, the bell, terms


@routes.get("/search")
def search(ctx: C, q: str = "") -> Response:
    """Posts and comments, only from groups the searcher may read (design §13)."""
    found: list[dict[str, Any]] = []
    words = " ".join(w for w in q.replace('"', " ").split() if w.isalnum() or w.replace("-", "").isalnum())[:200]
    if words:
        groups: dict[str, sqlite3.Row | None] = {}
        for r in ctx.conn.execute(
            "SELECT kind, ref, group_id, snippet(search, 0, '[', ']', '…', 16) AS snip FROM search"
            " WHERE search MATCH ? ORDER BY rank LIMIT 200",
            (" ".join(f'"{w}"' for w in words.split()),),
        ):
            gid = r["group_id"]
            if gid not in groups:
                groups[gid] = community.find(ctx.conn, gid)
            group = groups[gid]
            if group is None or not access.can(ctx.viewer, "read", group):
                continue
            post_id = r["ref"]
            if r["kind"] == "comment":
                c = ctx.conn.execute("SELECT post_id FROM comments WHERE id = ?", (r["ref"],)).fetchone()
                if c is None:
                    continue
                post_id = c["post_id"]
            p = ctx.conn.execute("SELECT status FROM posts WHERE id = ?", (post_id,)).fetchone()
            if p is None or p["status"] != "published":
                continue
            found.append({"group": group["name"], "path": f"/{group['slug']}/posts/{post_id}",
                          "kind": r["kind"], "snippet": r["snip"]})  # fmt: skip
            if len(found) >= 50:
                break
    return ctx.page("search.html", q=q, found=found, mine=my_groups(ctx))


@routes.get("/notifications")
def notifications(ctx: C) -> Response:
    person = ctx.need()
    shown = notify.visible(ctx.conn, person)
    response = ctx.page("notifications.html", items=shown, mine=my_groups(ctx))
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE notifications SET read_at = ? WHERE person_id = ? AND read_at IS NULL", (now(), person["id"])
        )
    return response


@routes.get("/me/groups")
def my_groups_json(ctx: C) -> Response:
    """For Members' member home (design §11.2): the signed-in customer's groups, with each one's
    cover, unread count and latest activity. Same-site only: it's the customer's own session."""
    from fastapi.responses import JSONResponse

    if ctx.person is None:
        return JSONResponse({"signed_in": False, "groups": []}, headers={"Cache-Control": "no-store"})
    out = []
    for card in my_groups(ctx):
        unread = ctx.conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE person_id = ? AND group_id = ? AND read_at IS NULL",
            (ctx.person["id"], card["id"]),
        ).fetchone()[0]
        latest = ctx.conn.execute(
            "SELECT MAX(activity_at) FROM posts WHERE group_id = ? AND status = 'published'", (card["id"],)
        ).fetchone()[0]
        out.append({"id": card["id"], "name": card["name"], "url": f"{ctx.url}/{card['slug']}", "cover": card["cover"],
                    "unread": unread, "latest_activity": latest})  # fmt: skip
    return JSONResponse({"signed_in": True, "groups": out}, headers={"Cache-Control": "no-store"})


@routes.get("/terms")
def terms(ctx: C) -> Response:
    if ctx.look.terms_url:
        return RedirectResponse(ctx.look.terms_url, 303)
    return ctx.page("terms.html")


@routes.get("/unsubscribe/{token}")
def unsubscribe_page(ctx: C, token: str) -> Response:
    found = notify.check_unsubscribe(ctx.conn, token)
    if found is None:
        raise ProblemError(404, "not-found", "That link isn't right", "Change your emails on your account page.")
    return ctx.page("unsubscribe.html", token=token, kind=found[1])


@routes.post("/unsubscribe/{token}")
def unsubscribe(ctx: C, token: str) -> Response:
    """One click (and RFC 8058's one-click POST): no sign-in needed; the link itself is the proof."""
    found = notify.check_unsubscribe(ctx.conn, token)
    if found is None:
        raise ProblemError(404, "not-found", "That link isn't right")
    with transaction(ctx.conn):
        notify.set_email(ctx.conn, found[0], found[1], False)
    return ctx.page("message.html", title="Done", text="You won't get those emails any more.", back="/")


# ------------------------------------------------------------------------------------------
# Pictures and files


@routes.get("/m/{media_id}/{size}")
def media_file(ctx: C, request: Request, media_id: str, size: str) -> Response:
    """A picture or file, for whoever may see what it belongs to."""
    row = media.get(ctx.conn, media_id)
    if row is None or size not in ("large", "small", "file"):
        raise ProblemError(404, "not-found", "Not found")
    public = _may_see(ctx, row)
    if public is None:
        raise ProblemError(404, "not-found", "Not found")
    at = media.variant(row, size)
    cache = "public, max-age=86400" if public else "private, max-age=600"
    if at.storage == "s3":
        s3 = storage.active(ctx.conn)
        if s3 is None:
            raise ProblemError(404, "not-found", "Not found")
        extra = {"response-content-disposition": storage.disposition(row["filename"], row["kind"] == "image")}
        url = storage.presign(s3, "GET", at.key, storage.LINK_SECONDS, extra)
        return RedirectResponse(url, 302, headers={"Cache-Control": "private, max-age=300"})
    data = storage.read(ctx.conn, ctx.where, at)
    kind = "image/webp" if row["kind"] == "image" else row["content_type"]
    headers = {"Cache-Control": cache, "X-Content-Type-Options": "nosniff",
               "Content-Disposition": storage.disposition(row["filename"], row["kind"] == "image")}  # fmt: skip
    return Response(data, media_type=kind, headers=headers)


def _may_see(ctx: Ctx, row: sqlite3.Row) -> bool | None:
    """None: they may not. True: anyone may (it can be cached publicly). False: only them."""
    if row["owner_type"] == "person":
        return True
    if row["owner_type"] == "cover":
        group = community.find(ctx.conn, row["owner_id"])
        if group is None or not access.can(ctx.viewer, "see", group):
            return None
        return bool(group["visibility"] == "visible")
    post = ctx.conn.execute("SELECT * FROM posts WHERE id = ?", (row["owner_id"],)).fetchone()
    if post is None:
        return None
    group = community.find(ctx.conn, post["group_id"])
    if group is None or not access.can(ctx.viewer, "read", group):
        return None
    me = ctx.person["id"] if ctx.person is not None else ""
    if post["status"] == "published":
        return bool(group["access"] == "public")
    if post["status"] == "held" and (post["author_id"] == me or ctx.viewer.is_moderator(group["id"])):
        return False
    return None


# ------------------------------------------------------------------------------------------
# A group


@routes.get("/{slug}")
def group_feed(ctx: C, slug: str, sort: str = "", before: str = "") -> Response:
    group = open_group(ctx, slug)
    shown, cursor = (
        feed(ctx, group, "active" if sort == "active" else "new", before)
        if access.can(ctx.viewer, "read", group)
        else ([], "")
    )
    lessons = []
    if group["access"] == "paid" and access.can(ctx.viewer, "post", group):
        lessons = members_link.lessons(ctx.settings, ctx.where)
    response = group_page(ctx, group, "group.html", "", posts=shown, cursor=cursor, sort=sort, lessons=lessons)
    _mark_joined_notice(ctx, group)
    return response


def _mark_joined_notice(ctx: Ctx, group: sqlite3.Row) -> None:
    m = ctx.viewer.membership(group["id"])
    if m is not None and m["source"] == "post" and not m["joined_notice"]:
        with transaction(ctx.conn):
            ctx.conn.execute(
                "UPDATE memberships SET joined_notice = 1 WHERE group_id = ? AND person_id = ?",
                (group["id"], m["person_id"]),
            )


@routes.get("/{slug}/about")
def group_about(ctx: C, slug: str) -> Response:
    group = open_group(ctx, slug)
    hosts = [
        Names(ctx, group["id"])(r["person_id"])
        for r in ctx.conn.execute(
            "SELECT person_id FROM memberships WHERE group_id = ? AND role = 'host' AND status IN ('active', 'muted')",
            (group["id"],),
        )
    ]
    files = _files(ctx, group) if access.can(ctx.viewer, "read", group) else []
    return group_page(ctx, group, "about.html", "/about", hosts=hosts, files=files)


@routes.get("/{slug}/people")
def group_people(ctx: C, slug: str, q: str = "") -> Response:
    group = open_group(ctx, slug)
    words = q.strip().lower()
    names = Names(ctx, group["id"])
    people = []
    for r in ctx.conn.execute(
        "SELECT m.*, p.name, p.email FROM memberships m JOIN people p ON p.id = m.person_id"
        " WHERE m.group_id = ? AND m.status IN ('active', 'muted') AND p.deleted_at IS NULL"
        " ORDER BY CASE m.role WHEN 'host' THEN 0 WHEN 'moderator' THEN 1 ELSE 2 END, m.joined_at",
        (group["id"],),
    ):
        if words and words not in (r["name"] or "").lower():
            continue
        shown = names(r["person_id"])
        people.append(shown | {"joined": ctx.day(r["joined_at"]), "source": r["source"], "status": r["status"],
                               "muted_until": r["muted_until"]})  # fmt: skip
    return group_page(ctx, group, "people.html", "/people", people=people[:500], q=q)


@routes.get("/{slug}/events")
def group_events(ctx: C, slug: str, past: int = 0) -> Response:
    from ..clock import utc_in

    group = open_group(ctx, slug)
    if past:
        rows = ctx.conn.execute(
            "SELECT * FROM group_events WHERE group_id = ? AND ends_at <= ? ORDER BY starts_at DESC LIMIT 50",
            (group["id"], utc_in()),
        ).fetchall()
    else:
        rows = ctx.conn.execute(
            "SELECT * FROM group_events WHERE group_id = ? AND ends_at > ? ORDER BY starts_at LIMIT 100",
            (group["id"], utc_in()),
        ).fetchall()
    shown = [event_view(ctx, group, r) for r in rows]
    return group_page(ctx, group, "events.html", "/events", events=shown, past=bool(past))


def _files(ctx: Ctx, group: sqlite3.Row) -> list[dict[str, Any]]:
    me = ctx.person["id"] if ctx.person is not None else ""
    host = int(ctx.viewer.is_moderator(group["id"]))
    rows = ctx.conn.execute(
        "SELECT m.*, p.id AS post_id, p.body FROM media m JOIN posts p ON p.id = m.owner_id"
        " WHERE m.owner_type = 'post' AND m.kind = 'file' AND m.deleted_at IS NULL AND p.group_id = ?"
        " AND (p.status = 'published' OR (p.status = 'held' AND (p.author_id = ? OR ?)))"
        " ORDER BY m.created_at DESC LIMIT 200",
        (group["id"], me, host),
    ).fetchall()
    return [media.view(r, ctx.base) | {"post": f"/{group['slug']}/posts/{r['post_id']}", "day": ctx.day(r["created_at"])}
            for r in rows]  # fmt: skip


@routes.get("/{slug}/files")
def group_files(ctx: C, slug: str) -> Response:
    group = open_group(ctx, slug)
    files = _files(ctx, group) if access.can(ctx.viewer, "read", group) else []
    return group_page(ctx, group, "files.html", "/files", files=files)


@routes.get("/{slug}/posts/{ref}")
def post_page(ctx: C, slug: str, ref: str) -> Response:
    group = open_group(ctx, slug)
    post_id = ref.split("-", 1)[0]
    row = ctx.conn.execute("SELECT * FROM posts WHERE id = ? AND group_id = ?", (post_id, group["id"])).fetchone()
    me = ctx.person["id"] if ctx.person is not None else ""
    if row is not None and access.can(ctx.viewer, "read", group):
        visible = row["status"] == "published" or (
            row["status"] == "held" and (row["author_id"] == me or ctx.viewer.is_moderator(group["id"]))
        )
        if not visible:
            row = None
    elif row is not None and not access.can(ctx.viewer, "read", group):
        return group_page(ctx, group, "group.html", "")
    if row is None:
        raise ProblemError(404, "not-found", "That post has gone", "It may have been deleted.")
    names = Names(ctx, group["id"])
    liked = set()
    if ctx.person is not None:
        liked = {
            r["target_id"]
            for r in ctx.conn.execute(
                "SELECT target_id FROM reactions WHERE target_type = 'post' AND target_id = ? AND person_id = ?",
                (row["id"], me),
            )
        }
    shown = post_view(ctx, group, names, row, liked, latest=None)
    if ref != shown["path"].rsplit("/", 1)[1]:
        return RedirectResponse(ctx.base + shown["path"], 301)
    reason = access.why(ctx.viewer, "comment", group)
    return group_page(
        ctx, group, "post.html", "", post=shown,
        commenting={"ok": not reason, "code": access.code(reason), "words": access.words(reason)},
        public_page=group["access"] == "public" and row["status"] == "published",
    )  # fmt: skip
