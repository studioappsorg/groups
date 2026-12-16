"""The Demo module's sample business (StudioHub README "Demo accounts"; the format is
docs/Demo-format.md, format 1; the same as studioappsorg/demo docs/formats/groups.md).

StudioHub calls `GET /_studio/accounts/{a}/demo` (is the account empty?) and
`POST /_studio/accounts/{a}/demo/load`. Loading writes straight to the account's database in one
transaction, with the dates it's given: the groups, the people in them, their posts, comments,
likes and events. Nothing is emailed and nobody is notified, because what it loads is the past.

The sample people get Groups profiles under demo ids. When one of them signs in through the hub
for real, `membership.ensure_person` finds them by email and moves everything of theirs to their
customer id.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from typing import Any

from . import community, posts
from .db import now
from .ids import new_id

FORMAT = 1

DATA_TABLES = (
    # Children before parents. Settings, users, customers and the business's setup stay.
    "event_rsvps", "group_events", "reactions", "mentions", "comments", "posts", "reports", "notifications",
    "email_off", "mod_actions", "invites", "memberships", "group_rules", "group_products", "groups", "people",
    "link_previews", "hub_events", "hub_actions", "mail_queue", "audit_log",
)  # fmt: skip


def new_person_id() -> str:
    """A sample person's id until they first sign in (then it's their customer id)."""
    return "demo_" + secrets.token_hex(8)


class DemoError(ValueError):
    """The document can't be loaded; the message says why."""


def is_empty(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM groups LIMIT 1").fetchone() is None


def clear(conn: sqlite3.Connection) -> None:
    """Empty the account's community, for a reset. Call inside a transaction. Uploaded pictures
    stay in storage until the 30-day clean-up finds nothing pointing at them."""
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    for table in DATA_TABLES:
        if table in have:
            conn.execute(f"DELETE FROM {table}")
    conn.execute("UPDATE media SET deleted_at = ? WHERE deleted_at IS NULL", (now(),))
    conn.execute("DELETE FROM search")


def _moment(value: Any, what: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?(\.\d+)?Z", value):
        raise DemoError(f"{what}: {value!r} isn't a moment like 2026-12-01T22:15:00Z")
    return value


def load(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """Write the document. Call inside a transaction, on an empty account (or after clear)."""
    if body.get("format") != FORMAT:
        raise DemoError(f"Groups reads sample data format {FORMAT}")
    records: dict[str, Any] = body["records"]
    refs: dict[str, str] = body.get("refs") or {}
    time_zone = str((body.get("business") or {}).get("time_zone") or "")
    ids: dict[str, str] = {}
    warnings: list[str] = []
    counts = dict.fromkeys(("groups", "people", "posts", "comments", "likes", "events"), 0)

    people: dict[str, str] = {}
    groups: dict[str, str] = {}
    kinds: dict[str, str] = {}  # post and comment ids → which they are

    def person_of(key: str) -> str:
        if key not in people:
            raise DemoError(f"No person {key!r}")
        return people[key]

    # People: the staff (who host every group) and the community.
    staff = {s["key"] for s in records.get("staff", [])}
    for p in [*records.get("staff", []), *records.get("people", [])]:
        key, email = str(p["key"]), str(p["email"]).strip().lower()
        if key in people:
            raise DemoError(f"{key!r} is listed twice")
        found = conn.execute("SELECT id FROM people WHERE email = ?", (email,)).fetchone()
        if found:
            people[key] = ids[key] = found["id"]
            continue
        people[key] = ids[key] = new_person_id()
        at = _moment(p.get("created_at") or now(), key)
        conn.execute(
            "INSERT INTO people (id, email, name, age_confirmed, terms_at, digest, created_at)"
            " VALUES (?, ?, ?, '16', ?, ?, ?)",
            (ids[key], email, str(p["name"])[:80], at, "off" if key in staff else "weekly", at),
        )
        counts["people"] += 1

    # Groups, with their rules and (paid) the Members products that open them.
    for g in records.get("groups", []):
        products = []
        for p in g.get("products", []):
            product_id = refs.get(f"members.{p['key']}")
            if product_id:
                products.append({"id": product_id, "name": p.get("name", "")})
            else:
                warnings.append(f"{g['key']}: Members has no product {p['key']!r}, so nobody can buy their way in")
        access = g["access"]
        if access == "paid" and not products:
            access = "private"
            warnings.append(f"{g['key']}: made private, with no Members product to open it")
        try:
            made = community.GroupIn.model_validate({
                "name": g["name"], "slug": g.get("slug") or None, "description": g.get("description", ""),
                "about": g.get("about", ""), "rules": g.get("rules", []), "access": access, "products": products,
                "visibility": g.get("visibility", "visible"), "who_can_post": g.get("who_can_post", "members"),
                "join_mode": g.get("join_mode", "open"), "hold_new_posts": bool(g.get("hold_new_posts", False)),
            })  # fmt: skip
        except ValueError as exc:
            raise DemoError(f"Group {g.get('key')!r}: {exc}") from exc
        row = community.create(conn, made)
        at = _moment(g.get("created_at") or now(), g["key"])
        conn.execute("UPDATE groups SET created_at = ?, updated_at = ? WHERE id = ?", (at, at, row["id"]))
        groups[str(g["key"])] = ids[str(g["key"])] = row["id"]
        counts["groups"] += 1

    def group_of(key: str) -> str:
        if key not in groups:
            raise DemoError(f"No group {key!r}")
        return groups[key]

    for m in records.get("memberships", []):
        at = _moment(m["joined_at"], f"{m['group']}/{m['person']}")
        conn.execute(
            "INSERT OR IGNORE INTO memberships (group_id, person_id, role, status, source, posts_approved,"
            " joined_notice, access_checked_at, joined_at, updated_at) VALUES (?, ?, ?, 'active', ?, 5, 1, ?, ?, ?)",
            (group_of(m["group"]), person_of(m["person"]), m.get("role", "member"), m.get("source", "join"),
             now() if m.get("source") == "members" else None, at, at),
        )  # fmt: skip

    for p in records.get("posts", []):
        group_id, author = group_of(p["group"]), person_of(p["author"])
        at = _moment(p["at"], p["key"])
        post_id = ids[p["key"]] = new_id("post")
        kinds[post_id] = "post"
        conn.execute(
            "INSERT INTO posts (id, group_id, author_id, as_host, body, pinned, activity_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (post_id, group_id, author, int(p["author"] in staff or bool(p.get("as_host"))), p["body"],
             int(bool(p.get("pinned"))), at, at),
        )  # fmt: skip
        posts.index(conn, "post", post_id, group_id, p["body"])
        counts["posts"] += 1

    for c in records.get("comments", []):
        post_id = ids.get(c["post"], "")
        if kinds.get(post_id) != "post":
            raise DemoError(f"No post {c['post']!r}")
        group_id = conn.execute("SELECT group_id FROM posts WHERE id = ?", (post_id,)).fetchone()[0]
        at = _moment(c["at"], c["key"])
        comment_id = ids[c["key"]] = new_id("comment")
        kinds[comment_id] = "comment"
        conn.execute(
            "INSERT INTO comments (id, post_id, parent_id, author_id, as_host, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (comment_id, post_id, ids.get(c.get("parent") or ""), person_of(c["author"]), int(c["author"] in staff),
             c["body"], at),
        )  # fmt: skip
        conn.execute("UPDATE posts SET activity_at = MAX(activity_at, ?) WHERE id = ?", (at, post_id))
        posts.index(conn, "comment", comment_id, group_id, c["body"])
        counts["comments"] += 1

    for like in records.get("likes", []):
        target = ids.get(like["target"], "")
        kind = kinds.get(target, "")
        if not kind:
            raise DemoError(f"Nothing called {like['target']!r} to like")
        conn.execute(
            "INSERT OR IGNORE INTO reactions (target_type, target_id, person_id, created_at) VALUES (?, ?, ?, ?)",
            (kind, target, person_of(like["person"]), _moment(like["at"], like["target"])),
        )
        counts["likes"] += 1

    for e in records.get("events", []):
        at = _moment(e.get("created_at") or now(), e["key"])
        event_id = ids[e["key"]] = new_id("group_event")
        conn.execute(
            "INSERT INTO group_events (id, group_id, title, description, starts_at, ends_at, timezone, location,"
            " online_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, group_of(e["group"]), e["title"], e.get("description", ""), _moment(e["starts_at"], e["key"]),
             _moment(e["ends_at"], e["key"]), time_zone, e.get("location", ""), e.get("online_url", ""), at, at),
        )  # fmt: skip
        for key in e.get("going", []):
            conn.execute(
                "INSERT OR IGNORE INTO event_rsvps (event_id, person_id, created_at) VALUES (?, ?, ?)",
                (event_id, person_of(key), at),
            )
        counts["events"] += 1

    # Someone whose purchase ran out long ago and who deleted their profile: their old posts stay,
    # as "Deleted account" (design §11).
    for key in records.get("deleted", []):
        person_id = person_of(key)
        conn.execute("UPDATE people SET deleted_at = ?, name = '', avatar_asset = '' WHERE id = ?", (now(), person_id))
        conn.execute(
            "UPDATE memberships SET status = 'revoked', updated_at = ? WHERE person_id = ?", (now(), person_id)
        )

    for (post_id,) in conn.execute("SELECT id FROM posts").fetchall():
        posts.recount(conn, post_id)
    conn.execute(
        "UPDATE posts SET like_count = (SELECT COUNT(*) FROM reactions r"
        " WHERE r.target_type = 'post' AND r.target_id = posts.id)"
    )
    conn.execute(
        "UPDATE comments SET like_count = (SELECT COUNT(*) FROM reactions r"
        " WHERE r.target_type = 'comment' AND r.target_id = comments.id)"
    )
    return {"ids": ids, "counts": counts, "warnings": warnings}
