"""Notifications (design §9): the bell, immediate emails, and digests.

Each group has a level for each person: All posts · Highlights (host posts and replies to me) ·
Off. What makes a notification:

    reply           someone commented on your post            Highlights and All
    comment_reply   someone replied to your comment           Highlights and All
    mention         someone @mentioned you                    Highlights and All
    announcement    a host posted                             Highlights and All
    post            someone posted                            All
    event           an event starts in 24 hours / 1 hour      Highlights and All
    request         someone asked to join (to hosts)          always
    report          something was reported (to hosts)         always

Replies, mentions and announcements are emailed straight away (by the worker, so a page never waits
for the mail server); new posts go in the daily or weekly digest each person chooses. Every email
has a one-click unsubscribe for its kind. Everything is checked against `access.can` before it's
made, shown or sent, so someone who's left a group or lost access hears nothing more from it.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
from typing import Any

from . import access, clock, mailout, tenancy
from .config import Settings
from .db import connect, now, transaction
from .ids import new_id
from .worker import JOBS, Job

log = logging.getLogger("groups.notify")

IMMEDIATE = {"reply": "replies", "comment_reply": "replies", "mention": "mentions", "announcement": "announcements",
             "event": "events"}  # fmt: skip
"""Kinds emailed straight away, and the unsubscribe each belongs to."""
EMAIL_KINDS = ("replies", "mentions", "announcements", "events", "digest")
HIGHLIGHTS = {"reply", "comment_reply", "mention", "announcement", "event"}


def _can_read(conn: sqlite3.Connection, group: sqlite3.Row, person_id: str) -> bool:
    person = conn.execute("SELECT * FROM people WHERE id = ? AND deleted_at IS NULL", (person_id,)).fetchone()
    if person is None:
        return False
    viewer = access.viewer_for(conn, person)
    # Only people in the group hear from it (not passers-by in a public group).
    return viewer.is_member(group["id"]) and access.can(viewer, "read", group)


def _level(conn: sqlite3.Connection, group_id: str, person_id: str) -> str:
    row = conn.execute(
        "SELECT notify_level FROM memberships WHERE group_id = ? AND person_id = ?", (group_id, person_id)
    ).fetchone()
    return str(row["notify_level"]) if row else "off"


def add(
    conn: sqlite3.Connection, group: sqlite3.Row, person_id: str, kind: str, ref: dict[str, Any],
    check_level: bool = True,
) -> bool:  # fmt: skip
    """Call inside a transaction. True if it was made."""
    if check_level:
        level = _level(conn, group["id"], person_id)
        if level == "off" or (level == "highlights" and kind not in HIGHLIGHTS):
            return False
        if not _can_read(conn, group, person_id):
            return False
    conn.execute(
        "INSERT INTO notifications (id, person_id, kind, group_id, ref, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (new_id("notification"), person_id, kind, group["id"], json.dumps(ref), now()),
    )
    return True


def after_post(conn: sqlite3.Connection, group: sqlite3.Row, post: sqlite3.Row, author_name: str) -> None:
    """A post went up (published). Call inside a transaction."""
    told: set[str] = {post["author_id"]}
    ref = {"post_id": post["id"], "actor": author_name, "group": group["name"], "slug": group["slug"],
           "text": _snippet(post["body"])}  # fmt: skip
    for r in conn.execute(
        "SELECT person_id FROM mentions WHERE target_type = 'post' AND target_id = ?", (post["id"],)
    ).fetchall():
        if r["person_id"] not in told and add(conn, group, r["person_id"], "mention", ref):
            told.add(r["person_id"])
    kind = "announcement" if post["as_host"] else "post"
    for r in conn.execute(
        "SELECT person_id FROM memberships WHERE group_id = ? AND status IN ('active', 'muted')", (group["id"],)
    ).fetchall():
        if r["person_id"] not in told and add(conn, group, r["person_id"], kind, ref):
            told.add(r["person_id"])


def after_comment(
    conn: sqlite3.Connection, group: sqlite3.Row, post: sqlite3.Row, comment: sqlite3.Row, author_name: str
) -> None:
    """A comment went up (published). Call inside a transaction."""
    told: set[str] = {comment["author_id"]}
    ref = {"post_id": post["id"], "comment_id": comment["id"], "actor": author_name, "group": group["name"],
           "slug": group["slug"], "text": _snippet(comment["body"])}  # fmt: skip
    if comment["parent_id"]:
        parent = conn.execute("SELECT author_id FROM comments WHERE id = ?", (comment["parent_id"],)).fetchone()
        if parent and parent["author_id"] not in told and add(conn, group, parent["author_id"], "comment_reply", ref):
            told.add(parent["author_id"])
    if post["author_id"] not in told and add(conn, group, post["author_id"], "reply", ref):
        told.add(post["author_id"])
    for r in conn.execute(
        "SELECT person_id FROM mentions WHERE target_type = 'comment' AND target_id = ?", (comment["id"],)
    ).fetchall():
        if r["person_id"] not in told and add(conn, group, r["person_id"], "mention", ref):
            told.add(r["person_id"])


def to_hosts(conn: sqlite3.Connection, group: sqlite3.Row, kind: str, ref: dict[str, Any]) -> None:
    """Join requests and reports, to the group's hosts and moderators. Call inside a transaction."""
    for r in conn.execute(
        "SELECT person_id FROM memberships WHERE group_id = ? AND status IN ('active', 'muted')"
        " AND role IN ('host', 'moderator')",
        (group["id"],),
    ).fetchall():
        add(conn, group, r["person_id"], kind, ref, check_level=False)


def _snippet(body: str) -> str:
    from .posts import for_display

    text = " ".join(for_display(body).replace("**", "").split())
    return text[:140] + ("…" if len(text) > 140 else "")


# ------------------------------------------------------------------------------------------
# What the bell shows


WORDS = {
    "reply": "{actor} commented on your post in {group}",
    "comment_reply": "{actor} replied to your comment in {group}",
    "mention": "{actor} mentioned you in {group}",
    "announcement": "{actor} posted an announcement in {group}",
    "post": "{actor} posted in {group}",
    "event": "{title} starts {when} in {group}",
    "request": "{actor} asked to join {group}",
    "report": "Something was reported in {group}",
    "joined": "You've joined {group}",
}


def sentence(kind: str, ref: dict[str, Any]) -> str:
    try:
        return WORDS.get(kind, "{group}").format(
            **{k: str(v) for k, v in ref.items()} | {"group": ref.get("group", "")}
        )
    except (KeyError, IndexError):
        return str(ref.get("group", ""))


def visible(conn: sqlite3.Connection, person: sqlite3.Row, limit: int = 50) -> list[dict[str, Any]]:
    """The bell: newest first, only from groups they may still read."""
    viewer = access.viewer_for(conn, person)
    groups: dict[str, sqlite3.Row | None] = {}
    out = []
    for r in conn.execute(
        "SELECT * FROM notifications WHERE person_id = ? ORDER BY created_at DESC LIMIT ?", (person["id"], limit * 2)
    ).fetchall():
        if r["group_id"] not in groups:
            groups[r["group_id"]] = conn.execute(
                "SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (r["group_id"],)
            ).fetchone()
        group = groups[r["group_id"]]
        if group is None or not access.can(viewer, "read", group):
            continue
        ref = json.loads(r["ref"])
        out.append({"id": r["id"], "kind": r["kind"], "ref": ref, "text": sentence(r["kind"], ref),
                    "read": bool(r["read_at"]), "at": r["created_at"], "slug": group["slug"]})  # fmt: skip
        if len(out) >= limit:
            break
    return out


def unread(conn: sqlite3.Connection, person_id: str) -> int:
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE person_id = ? AND read_at IS NULL", (person_id,)
        ).fetchone()[0]
    )


# ------------------------------------------------------------------------------------------
# Unsubscribing with one click


def unsubscribe_token(conn: sqlite3.Connection, person_id: str, kind: str) -> str:
    from .storage import secret

    mac = hmac.new(secret(conn), f"unsub:{person_id}:{kind}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{person_id}.{kind}.{mac}"


def check_unsubscribe(conn: sqlite3.Connection, token: str) -> tuple[str, str] | None:
    try:
        person_id, kind, mac = token.split(".")
    except ValueError:
        return None
    if kind not in EMAIL_KINDS:
        return None
    good = unsubscribe_token(conn, person_id, kind).rsplit(".", 1)[1]
    return (person_id, kind) if hmac.compare_digest(mac, good) else None


def emails_off(conn: sqlite3.Connection, person_id: str) -> set[str]:
    return {r["kind"] for r in conn.execute("SELECT kind FROM email_off WHERE person_id = ?", (person_id,))}


def set_email(conn: sqlite3.Connection, person_id: str, kind: str, on: bool) -> None:
    if on:
        conn.execute("DELETE FROM email_off WHERE person_id = ? AND kind = ?", (person_id, kind))
    else:
        conn.execute("INSERT OR IGNORE INTO email_off (person_id, kind, at) VALUES (?, ?, ?)", (person_id, kind, now()))


# ------------------------------------------------------------------------------------------
# Sending (the worker)


def _footer(base: str, token: str, what: str) -> str:
    return f"\n\n—\nStop these emails ({what}): {base}/unsubscribe/{token}\nChoose what you get: {base}/account\n"


def send_immediate(conn: sqlite3.Connection, base: str, business: str) -> int:
    """Email the replies, mentions, announcements and reminders not emailed yet (one each)."""
    rows = conn.execute(
        "SELECT n.*, p.email, p.name FROM notifications n JOIN people p ON p.id = n.person_id"
        " WHERE n.emailed_at IS NULL AND n.read_at IS NULL AND n.created_at > ? AND p.deleted_at IS NULL"
        " ORDER BY n.created_at LIMIT 200",
        (clock.utc_in(days=-1),),
    ).fetchall()
    sent = 0
    for r in rows:
        kind = IMMEDIATE.get(r["kind"])
        with transaction(conn):
            conn.execute("UPDATE notifications SET emailed_at = ? WHERE id = ?", (now(), r["id"]))
            if kind is None or kind in emails_off(conn, r["person_id"]):
                continue
            group = conn.execute(
                "SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (r["group_id"],)
            ).fetchone()
            if group is None or not _can_read(conn, group, r["person_id"]):
                continue
            ref = json.loads(r["ref"])
            link = f"{base}/{group['slug']}" + (f"/posts/{ref['post_id']}" if ref.get("post_id") else "")
            if r["kind"] == "event":
                link = f"{base}/{group['slug']}/events#{ref.get('event_id', '')}"
            if ref.get("comment_id"):
                link += f"#{ref['comment_id']}"
            text = sentence(r["kind"], ref)
            quote = f"\n\n“{ref['text']}”" if ref.get("text") else ""
            mailout.queue(
                conn, r["email"], text,
                f"{text}.{quote}\n\nOpen it: {link}"
                + _footer(base, unsubscribe_token(conn, r["person_id"], kind), kind) + f"{business}\n",
            )  # fmt: skip
            sent += 1
    return sent


def send_digests(conn: sqlite3.Connection, base: str, business: str, today_key: str, weekly_day: bool) -> int:
    """New posts in each person's groups since their last digest, filtered by what they may read."""
    sent = 0
    people = conn.execute("SELECT * FROM people WHERE deleted_at IS NULL AND digest != 'off'").fetchall()
    for person in people:
        if person["digest"] == "weekly" and not weekly_day:
            continue
        key = f"digest:{person['id']}"
        last = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if last is not None and json.loads(last["value"]).get("day") == today_key:
            continue
        since = (
            json.loads(last["value"]).get("at")
            if last
            else clock.utc_in(days=-7 if person["digest"] == "weekly" else -1)
        )
        viewer = access.viewer_for(conn, person)
        lines: list[str] = []
        for group_id in [g for g in viewer.memberships if viewer.is_member(g)]:
            group = conn.execute("SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (group_id,)).fetchone()
            if group is None or not access.can(viewer, "read", group) or _level(conn, group_id, person["id"]) == "off":
                continue
            new = conn.execute(
                "SELECT p.*, pe.name AS author FROM posts p LEFT JOIN people pe ON pe.id = p.author_id"
                " WHERE p.group_id = ? AND p.status = 'published' AND p.created_at > ? AND p.author_id != ?"
                " ORDER BY p.created_at DESC LIMIT 6",
                (group_id, since, person["id"]),
            ).fetchall()
            if new:
                lines.append(f"\n{group['name']}")
                for p in new:
                    lines.append(f"  • {p['author'] or 'Someone'}: {_snippet(p['body']) or '(a picture)'}")
                    lines.append(f"    {base}/{group['slug']}/posts/{p['id']}")
        with transaction(conn):
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, json.dumps({"day": today_key, "at": now()}), now()),
            )
            if not lines or "digest" in emails_off(conn, person["id"]):
                continue
            period = "this week" if person["digest"] == "weekly" else "today"
            mailout.queue(
                conn, person["email"], f"New in {business}'s groups {period}",
                f"Here's what's new in your groups {period}:\n" + "\n".join(lines)
                + _footer(base, unsubscribe_token(conn, person["id"], "digest"), "digest") + f"{business}\n",
            )  # fmt: skip
            sent += 1
    return sent


def remind(conn: sqlite3.Connection) -> int:
    """Event reminders, 24 hours and 1 hour before, to members (Highlights and All). Call often."""
    made = 0
    for hours, column in ((24, "reminded_24"), (1, "reminded_1")):
        due = conn.execute(
            f"SELECT * FROM group_events WHERE cancelled_at IS NULL AND {column} = 0 AND starts_at > ? AND starts_at <= ?",
            (clock.utc_in(), clock.utc_in(hours=hours)),
        ).fetchall()
        for event in due:
            with transaction(conn):
                conn.execute(f"UPDATE group_events SET {column} = 1 WHERE id = ?", (event["id"],))
                group = conn.execute(
                    "SELECT * FROM groups WHERE id = ? AND deleted_at IS NULL", (event["group_id"],)
                ).fetchone()
                if group is None:
                    continue
                ref = {"event_id": event["id"], "title": event["title"], "group": group["name"], "slug": group["slug"],
                       "when": "tomorrow" if hours == 24 else "in an hour"}  # fmt: skip
                for r in conn.execute(
                    "SELECT person_id FROM memberships WHERE group_id = ? AND status IN ('active', 'muted')",
                    (group["id"],),
                ).fetchall():
                    made += add(conn, group, r["person_id"], "event", ref)
    return made


def run(settings: Settings) -> None:
    from .portal import community_url

    for where, row in tenancy.each_account(settings):
        conn = connect(where.database_path)
        try:
            base = community_url(settings, where)
            remind(conn)
            send_immediate(conn, base, row["name"] or "Groups")
            local = clock.local_now(conn)
            if local.hour >= 7:  # digests go out in the morning, business time
                send_digests(conn, base, row["name"] or "Groups", local.date().isoformat(), local.weekday() == 0)
            # Old notifications go after 90 days.
            conn.execute("DELETE FROM notifications WHERE created_at < ?", (clock.utc_in(days=-90),))
        except Exception:
            log.exception("Notifications failed for %s", where.account_id)
        finally:
            conn.close()


JOBS.append(Job("notify", 30, run))
