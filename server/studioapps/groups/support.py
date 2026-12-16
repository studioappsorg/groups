"""Reports for the business's staff, and Studio Apps support on hosted installs (design §8, §10).

Each business moderates its own groups. On the hosted service Studio Apps is the host too: a
report marked "Tell Studio Apps too" is escalated, and Studio Apps support, let into the account by
its owner (StudioHub > People > Let support in), can see the reported thread, remove it, or
suspend the group. Support is recognised by its email (GROUPS_SUPPORT_EMAIL, the hub's
STUDIOHUB_SUPPORT_EMAIL), and everything it does is in that business's moderation log marked
"Studio Apps". Studio Apps doesn't browse communities: it acts on what's reported to it.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any

from . import membership, posts
from .auth import Principal
from .db import now
from .ids import new_id


def support_email() -> str:
    return os.environ.get("GROUPS_SUPPORT_EMAIL", "").strip().lower()


def is_support(main: sqlite3.Connection, who: Principal) -> bool:
    wanted = support_email()
    if not wanted or who.kind != "user":
        return False
    row = main.execute("SELECT email FROM users WHERE id = ?", (who.id,)).fetchone()
    return row is not None and str(row["email"]).lower() == wanted


def log(
    conn: sqlite3.Connection, group_id: str, who: Principal, support: bool, action: str, target_type: str,
    target_id: str, detail: str = "",
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO mod_actions (id, group_id, actor_id, actor_name, actor_kind, action, target_type, target_id,"
        " detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("mod_action"), group_id, who.id, "Studio Apps" if support else who.name,
         "studioapps" if support else "staff", action, target_type, target_id, detail[:500], now()),
    )  # fmt: skip


def report_view(conn: sqlite3.Connection, r: sqlite3.Row, base: str) -> dict[str, Any]:
    """A report, with what was reported and its thread, so it can be judged without opening the group."""
    table = "posts" if r["target_type"] == "post" else "comments"
    target = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (r["target_id"],)).fetchone()
    group = conn.execute("SELECT id, name, slug, suspended_at FROM groups WHERE id = ?", (r["group_id"],)).fetchone()
    post = None
    if target is not None:
        post = (
            target
            if r["target_type"] == "post"
            else conn.execute("SELECT * FROM posts WHERE id = ?", (target["post_id"],)).fetchone()
        )

    def who(person_id: str) -> str:
        person = membership.person(conn, person_id)
        return membership.shown_name(person, membership.of(conn, r["group_id"], person_id))

    thread = []
    if post is not None:
        thread = [
            {"id": c["id"], "author": who(c["author_id"]), "body": posts.for_display(c["body"]), "status": c["status"],
             "at": c["created_at"]}
            for c in conn.execute("SELECT * FROM comments WHERE post_id = ? ORDER BY created_at LIMIT 100", (post["id"],))
        ]  # fmt: skip
    reporter = membership.person(conn, r["reporter_id"])
    return {
        "id": r["id"], "reason": r["reason"], "note": r["note"], "escalated": bool(r["escalated"]),
        "status": r["status"], "created_at": r["created_at"], "resolved_at": r["resolved_at"],
        "target_type": r["target_type"], "target_id": r["target_id"],
        "reporter": membership.shown_name(reporter, None),
        "group": {"id": group["id"], "name": group["name"], "suspended": bool(group["suspended_at"])} if group else None,
        "item": {"author": who(target["author_id"]), "body": posts.for_display(target["body"]), "status": target["status"]}
        if target is not None else None,
        "post": {"author": who(post["author_id"]), "body": posts.for_display(post["body"]), "status": post["status"],
                 "url": f"{base}/{group['slug']}/posts/{post['id']}" if group else ""} if post is not None else None,
        "thread": thread,
    }  # fmt: skip
