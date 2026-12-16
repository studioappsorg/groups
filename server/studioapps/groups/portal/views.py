"""Turning rows into what the community's pages show: posts, comments, people and groups."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from markupsafe import Markup

from .. import access, community, media, membership, posts
from . import Ctx, render_markdown

LONG = 600
"""Posts longer than this are cut, with See more."""


class Names:
    """Who wrote what, looked up once per page."""

    def __init__(self, ctx: Ctx, group_id: str) -> None:
        self.ctx, self.group_id = ctx, group_id
        self.seen: dict[str, dict[str, Any]] = {}

    def __call__(self, person_id: str) -> dict[str, Any]:
        if person_id not in self.seen:
            conn = self.ctx.conn
            person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            member = membership.of(conn, self.group_id, person_id)
            name = membership.shown_name(person, member)
            gone = name == "Deleted account"
            avatar = ""
            if not gone and person is not None and person["avatar_asset"]:
                avatar = f"{self.ctx.base}/m/{person['avatar_asset']}/small"
            self.seen[person_id] = {
                "id": "" if gone else person_id,
                "name": name,
                "initial": (name[:1] or "?").upper(),
                "avatar": avatar,
                "gone": gone,
                "role": member["role"] if member is not None and member["status"] in access.IN else "",
            }
        return self.seen[person_id]


def body_html(text: str) -> Markup:
    return render_markdown(posts.for_display(text))


def comment_view(ctx: Ctx, names: Names, row: sqlite3.Row, liked: set[str], host: bool) -> dict[str, Any]:
    author = names(row["author_id"])
    mine = ctx.person is not None and row["author_id"] == ctx.person["id"]
    return {
        "id": row["id"],
        "parent_id": row["parent_id"] or "",
        "author": author,
        "host_badge": bool(row["as_host"]) and not author["gone"],
        "html": body_html(row["body"]),
        "body": row["body"],
        "ago": ctx.ago(row["created_at"]),
        "at": row["created_at"],
        "edited": bool(row["edited_at"]),
        "held": row["status"] == "held",
        "likes": row["like_count"],
        "liked": row["id"] in liked,
        "preview": shown_preview(ctx, row["link_preview"]),
        "can_edit": mine,
        "can_delete": mine or host,
        "replies": [],
    }


def _liked(ctx: Ctx, kind: str, ids: list[str]) -> set[str]:
    if ctx.person is None or not ids:
        return set()
    marks = ",".join("?" * len(ids))
    return {
        r["target_id"]
        for r in ctx.conn.execute(
            f"SELECT target_id FROM reactions WHERE target_type = ? AND person_id = ? AND target_id IN ({marks})",
            (kind, ctx.person["id"], *ids),
        )
    }


def comments_of(
    ctx: Ctx, names: Names, post_id: str, host: bool, latest: int | None = None
) -> tuple[list[dict[str, Any]], int]:
    """Top-level comments with their replies: all of them, or only the `latest` few (the feed).
    Returns (comments, how many top-level comments there are)."""
    me = ctx.person["id"] if ctx.person is not None else ""
    rows = ctx.conn.execute(
        "SELECT * FROM comments WHERE post_id = ? AND (status = 'published' OR (status = 'held' AND (author_id = ? OR ?)))"
        " ORDER BY created_at",
        (post_id, me, int(host)),
    ).fetchall()
    liked = _liked(ctx, "comment", [r["id"] for r in rows])
    top: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for r in rows:
        view = comment_view(ctx, names, r, liked, host)
        if r["parent_id"] and r["parent_id"] in by_id:
            by_id[r["parent_id"]]["replies"].append(view)
        elif not r["parent_id"]:
            by_id[r["id"]] = view
            top.append(view)
    total = len(top)
    if latest is not None:
        top = top[-latest:] if latest else []
    return top, total


def shown_preview(ctx: Ctx, stored: str) -> dict[str, str] | None:
    """A link preview, with its picture as kept here. Never an outside address: readers' browsers
    don't ask the linked site for anything."""
    if not stored:
        return None
    found: dict[str, str] = json.loads(stored)
    found.pop("image", None)
    if found.get("picture"):
        found["image"] = f"{ctx.base}/m/{found['picture']}/small"
    return found


def post_view(
    ctx: Ctx, group: sqlite3.Row, names: Names, row: sqlite3.Row, liked: set[str], latest: int | None = 2
) -> dict[str, Any]:
    host = ctx.viewer.is_moderator(group["id"])
    author = names(row["author_id"])
    mine = ctx.person is not None and row["author_id"] == ctx.person["id"]
    pictures, file = [], None
    for m in ctx.conn.execute(
        "SELECT * FROM media WHERE owner_type = 'post' AND owner_id = ? AND deleted_at IS NULL ORDER BY position",
        (row["id"],),
    ):
        if m["position"] <= 0:
            continue  # a video's or link preview's picture
        if m["kind"] == "image":
            pictures.append(media.view(m, ctx.base))
        else:
            file = media.view(m, ctx.base)
    embed = posts.embed_of(row["embed"])
    video = None
    if embed is not None:
        video = {
            "provider": embed.provider,
            "player": embed.player,
            "title": embed.title,
            "picture": f"{ctx.base}/m/{embed.thumbnail}/large" if embed.thumbnail else "",
            "url": embed.url,
        }
    comments, total = comments_of(ctx, names, row["id"], host, latest)
    slug = posts.slug_of(row["body"])
    path = f"/{group['slug']}/posts/{row['id']}" + (f"-{slug}" if slug else "")
    return {
        "id": row["id"],
        "path": path,
        "url": ctx.url + path,
        "author": author,
        "host_badge": bool(row["as_host"]) and not author["gone"],
        "html": body_html(row["body"]),
        "body": row["body"],
        "long": len(row["body"]) > LONG or row["body"].count("\n") > 8,
        "ago": ctx.ago(row["created_at"]),
        "at": row["created_at"],
        "edited": bool(row["edited_at"]),
        "pinned": bool(row["pinned"]),
        "held": row["status"] == "held",
        "pictures": pictures,
        "video": video,
        "preview": shown_preview(ctx, row["link_preview"]),
        "file": file,
        "lesson": json.loads(row["lesson_ref"]) if row["lesson_ref"] else None,
        "likes": row["like_count"],
        "liked": row["id"] in liked,
        "comment_count": row["comment_count"],
        "comments": comments,
        "more_comments": max(0, total - len(comments)),
        "can_edit": mine,
        "can_delete": mine or host,
        "can_pin": ctx.viewer.is_host(group["id"]),
        "can_report": ctx.person is not None and not mine,
    }


def feed(
    ctx: Ctx, group: sqlite3.Row, sort: str, before: str = "", limit: int = 20
) -> tuple[list[dict[str, Any]], str]:
    """Pinned first (on the first page), then newest first, or by latest activity. Returns the
    posts and the cursor for the next page ("" at the end)."""
    me = ctx.person["id"] if ctx.person is not None else ""
    host = int(ctx.viewer.is_moderator(group["id"]))
    order = "activity_at" if sort == "active" else "created_at"
    visible = "(status = 'published' OR (status = 'held' AND (author_id = :me OR :host)))"
    rows: list[sqlite3.Row] = []
    if not before:
        rows += ctx.conn.execute(
            f"SELECT * FROM posts WHERE group_id = :g AND pinned = 1 AND {visible} ORDER BY created_at DESC",
            {"g": group["id"], "me": me, "host": host},
        ).fetchall()
    rows += ctx.conn.execute(
        f"SELECT * FROM posts WHERE group_id = :g AND pinned = 0 AND {visible}"
        f" AND (:before = '' OR {order} < :before) ORDER BY {order} DESC, id DESC LIMIT :n",
        {"g": group["id"], "me": me, "host": host, "before": before, "n": limit + 1},
    ).fetchall()
    unpinned = [r for r in rows if not r["pinned"]]
    more = len(unpinned) > limit
    if more:
        rows = rows[: len(rows) - 1]
    names = Names(ctx, group["id"])
    liked = _liked(ctx, "post", [r["id"] for r in rows])
    shown = [post_view(ctx, group, names, r, liked) for r in rows]
    cursor = rows[-1][order] if more and rows else ""
    return shown, cursor


def group_card(ctx: Ctx, row: sqlite3.Row) -> dict[str, Any]:
    gid = row["id"]
    return {
        "id": gid,
        "slug": row["slug"],
        "name": row["name"],
        "description": row["description"],
        "access": row["access"],
        "visibility": row["visibility"],
        "cover": f"{ctx.base}/m/{row['cover_asset']}/small" if row["cover_asset"] else "",
        "cover_large": f"{ctx.base}/m/{row['cover_asset']}/large" if row["cover_asset"] else "",
        "people": community.counts(ctx.conn, gid)["people"],
        "member": ctx.viewer.is_member(gid),
        "host": ctx.viewer.is_host(gid),
        "status": ctx.viewer.status(gid),
        "in_words": community.describe(row["access"], row["visibility"]),
    }


def my_groups(ctx: Ctx) -> list[dict[str, Any]]:
    if ctx.person is None:
        return []
    rows = ctx.conn.execute("SELECT * FROM groups WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE").fetchall()
    return [
        group_card(ctx, r)
        for r in rows
        if (ctx.viewer.is_member(r["id"]) or ctx.viewer.is_host(r["id"]))
        and (not r["suspended_at"] or ctx.viewer.staff)
    ]


def upcoming(ctx: Ctx, group: sqlite3.Row, limit: int = 3) -> list[dict[str, Any]]:
    from ..clock import utc_in

    rows = ctx.conn.execute(
        "SELECT * FROM group_events WHERE group_id = ? AND cancelled_at IS NULL AND ends_at > ? ORDER BY starts_at LIMIT ?",
        (group["id"], utc_in(), limit),
    ).fetchall()
    return [event_view(ctx, group, r) for r in rows]


def event_view(ctx: Ctx, group: sqlite3.Row, row: sqlite3.Row) -> dict[str, Any]:
    member = ctx.viewer.is_member(group["id"]) or ctx.viewer.is_host(group["id"])
    going = 0
    mine = False
    for r in ctx.conn.execute("SELECT person_id FROM event_rsvps WHERE event_id = ?", (row["id"],)):
        going += 1
        mine = mine or (ctx.person is not None and r["person_id"] == ctx.person["id"])
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "when": ctx.when(row["starts_at"]),
        "starts_at": row["starts_at"],
        "ends_at": row["ends_at"],
        "location": row["location"],
        "online_url": row["online_url"] if member else "",
        "online": bool(row["online_url"]),
        "cancelled": bool(row["cancelled_at"]),
        "source": row["source"],
        "going": going,
        "mine": mine,
        "can_rsvp": member and not row["cancelled_at"],
    }
