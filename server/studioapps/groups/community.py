"""Groups themselves: their settings (design §4), rules and linked Members products.

Two settings are independent: **access** (public, private or paid: who can read and join) and
**visibility** (visible or hidden: whether the group can be seen at all). Public groups are always
visible. Course groups start Paid + Hidden.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError, model_validator

from .db import now
from .errors import ProblemError, not_found
from .ids import new_id
from .schemas import Strict

Access = Literal["public", "private", "paid"]
Visibility = Literal["visible", "hidden"]
NotifyLevel = Literal["all", "highlights", "off"]

RESERVED = {"m", "s", "static", "signin", "signup", "signout", "link", "account", "terms", "discover", "search",
            "notifications", "invite", "feed", "sitemap.xml", "manifest.webmanifest", "icon.svg", "me", "api",
            "join", "new", "rss"}  # fmt: skip
"""Slugs a group can't have: the community's own pages are at those addresses."""

SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"
MAX_RULES = 20


def max_groups() -> int:
    """How many groups an account may have (GROUPS_MAX_GROUPS; 100 unless set). A sanity limit,
    and the hosted service's, not a price."""
    try:
        return max(1, int(os.environ.get("GROUPS_MAX_GROUPS", "100")))
    except ValueError:
        return 100


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "group"


class ProductLink(Strict):
    id: Annotated[str, Field(min_length=1, max_length=100)]
    name: Annotated[str, Field(max_length=200)] = ""


class GroupIn(Strict):
    """Everything about a group a host can set (design §4, §6.9)."""

    name: Annotated[str, Field(min_length=1, max_length=80)]
    slug: Annotated[str, Field(max_length=60, pattern=r"^([a-z0-9]+(-[a-z0-9]+)*)?$")] = ""
    """Its address: /g/<slug>. Empty: made from the name."""
    description: Annotated[str, Field(max_length=300)] = ""
    """The short line under its name, and on its listing card."""
    about: Annotated[str, Field(max_length=10_000)] = ""
    """Markdown, on the About tab."""
    access: Access = "public"
    visibility: Visibility = "visible"
    who_can_post: Literal["members", "hosts"] = "members"
    who_can_comment: Literal["members", "nobody"] = "members"
    join_mode: Literal["open", "approval"] = "open"
    """Public groups: open (anyone signed in joins), or approval (a host approves each person)."""
    hold_new_posts: bool = True
    """A new member's first posts wait for approval (design §8)."""
    hold_count: Annotated[int, Field(ge=1, le=10)] = 1
    adult_only: bool = False
    """18+ only."""
    default_notify: NotifyLevel = "highlights"
    course_url: Annotated[str, Field(max_length=1000, pattern=r"^(https?://\S+)?$")] = ""
    """The Members course it belongs to: "Open course" on the group's page."""
    rules: Annotated[list[Annotated[str, Field(min_length=1, max_length=500)]], Field(max_length=MAX_RULES)] = []
    products: Annotated[list[ProductLink], Field(max_length=50)] = []
    """The Members products that open a Paid group (any one of them, paid or free)."""
    bookings_types: Annotated[list[Annotated[str, Field(min_length=1, max_length=60)]], Field(max_length=20)] = []
    """Bookings class types whose classes show in the group's Events (behind StudioHub)."""

    @model_validator(mode="after")
    def _sensible(self) -> GroupIn:
        if self.access == "public" and self.visibility == "hidden":
            raise ValueError("Public groups are always visible: make it private or paid to hide it")
        if self.access != "paid":
            self.products = []
        return self


class GroupPatch(Strict):
    """Only what's sent changes."""

    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    slug: Annotated[str, Field(min_length=1, max_length=60, pattern=SLUG)] | None = None
    description: Annotated[str, Field(max_length=300)] | None = None
    about: Annotated[str, Field(max_length=10_000)] | None = None
    access: Access | None = None
    visibility: Visibility | None = None
    who_can_post: Literal["members", "hosts"] | None = None
    who_can_comment: Literal["members", "nobody"] | None = None
    join_mode: Literal["open", "approval"] | None = None
    hold_new_posts: bool | None = None
    hold_count: Annotated[int, Field(ge=1, le=10)] | None = None
    adult_only: bool | None = None
    default_notify: NotifyLevel | None = None
    course_url: Annotated[str, Field(max_length=1000, pattern=r"^(https?://\S+)?$")] | None = None
    rules: Annotated[list[Annotated[str, Field(min_length=1, max_length=500)]], Field(max_length=MAX_RULES)] | None = (
        None
    )
    products: Annotated[list[ProductLink], Field(max_length=50)] | None = None
    bookings_types: Annotated[list[Annotated[str, Field(min_length=1, max_length=60)]], Field(max_length=20)] | None = (
        None
    )


COLUMNS = (
    "name", "slug", "description", "about", "access", "visibility", "who_can_post", "who_can_comment", "join_mode",
    "hold_new_posts", "hold_count", "adult_only", "default_notify", "course_url",
)  # fmt: skip


def find(conn: sqlite3.Connection, slug_or_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM groups WHERE (id = ? OR slug = ?) AND deleted_at IS NULL", (slug_or_id, slug_or_id)
    ).fetchone()
    return row


def get(conn: sqlite3.Connection, slug_or_id: str) -> sqlite3.Row:
    row = find(conn, slug_or_id)
    if row is None:
        raise not_found("Group", slug_or_id)
    return row


def rules(conn: sqlite3.Connection, group_id: str) -> list[str]:
    return [
        r["text"]
        for r in conn.execute("SELECT text FROM group_rules WHERE group_id = ? ORDER BY position", (group_id,))
    ]


def products(conn: sqlite3.Connection, group_id: str) -> list[dict[str, str]]:
    return [
        {"id": r["product_id"], "name": r["name"]}
        for r in conn.execute("SELECT * FROM group_products WHERE group_id = ? ORDER BY name", (group_id,))
    ]


def counts(conn: sqlite3.Connection, group_id: str) -> dict[str, int]:
    people = conn.execute(
        "SELECT COUNT(*) FROM memberships WHERE group_id = ? AND status IN ('active', 'muted')", (group_id,)
    ).fetchone()[0]
    waiting = conn.execute(
        "SELECT COUNT(*) FROM memberships WHERE group_id = ? AND status = 'pending'", (group_id,)
    ).fetchone()[0]
    reports = conn.execute(
        "SELECT COUNT(*) FROM reports WHERE group_id = ? AND status = 'open'", (group_id,)
    ).fetchone()[0]
    held = conn.execute(
        "SELECT (SELECT COUNT(*) FROM posts WHERE group_id = ? AND status = 'held')"
        " + (SELECT COUNT(*) FROM comments c JOIN posts p ON p.id = c.post_id WHERE p.group_id = ? AND c.status = 'held')",
        (group_id, group_id),
    ).fetchone()[0]
    return {"people": people, "waiting": waiting + reports + held, "reports": reports}


def describe(access: str, visibility: str) -> str:
    """Access and visibility in plain words, as the About tab says them (design §6.6)."""
    if access == "public":
        return "Public · anyone can read it; members post"
    who = "people with access" if access == "paid" else "members"
    seen = "hidden: only " + who + " can find it" if visibility == "hidden" else "visible: anyone can find it"
    kind = "Paid" if access == "paid" else "Private"
    return f"{kind} · only {who} can read it · {seen}"


def _free_slug(conn: sqlite3.Connection, wanted: str, own: str = "") -> str:
    base = wanted if wanted not in RESERVED else f"{wanted}-group"
    slug, n = base, 2
    while conn.execute("SELECT 1 FROM groups WHERE slug = ? AND id != ?", (slug, own)).fetchone():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _check_slug(conn: sqlite3.Connection, slug: str, own: str) -> None:
    if slug in RESERVED:
        raise ProblemError(409, "slug-reserved", "That address is taken", f"/{slug} is one of the community's pages.")
    if conn.execute("SELECT 1 FROM groups WHERE slug = ? AND id != ?", (slug, own)).fetchone():
        raise ProblemError(409, "slug-taken", "Another group has that address", "Choose another address.")


def _put_rules(conn: sqlite3.Connection, group_id: str, texts: list[str]) -> None:
    conn.execute("DELETE FROM group_rules WHERE group_id = ?", (group_id,))
    for n, text in enumerate(texts):
        conn.execute(
            "INSERT INTO group_rules (id, group_id, position, text) VALUES (?, ?, ?, ?)",
            (new_id("rule"), group_id, n, text),
        )


def _put_products(conn: sqlite3.Connection, group_id: str, links: list[ProductLink]) -> None:
    conn.execute("DELETE FROM group_products WHERE group_id = ?", (group_id,))
    for link in {p.id: p for p in links}.values():
        conn.execute(
            "INSERT INTO group_products (group_id, product_id, name) VALUES (?, ?, ?)", (group_id, link.id, link.name)
        )


def create(conn: sqlite3.Connection, body: GroupIn) -> sqlite3.Row:
    """Call inside a transaction."""
    group_id = new_id("group")
    if body.slug:
        _check_slug(conn, body.slug, "")
        slug = body.slug
    else:
        slug = _free_slug(conn, slugify(body.name))
    values = body.model_dump(include=set(COLUMNS)) | {"slug": slug}
    values = {k: int(v) if isinstance(v, bool) else v for k, v in values.items()}
    columns = ", ".join(COLUMNS)
    marks = ", ".join(f":{c}" for c in COLUMNS)
    conn.execute(
        f"INSERT INTO groups (id, {columns}, created_at, updated_at) VALUES (:id, {marks}, :at, :at)",
        values | {"id": group_id, "at": now()},
    )
    _put_rules(conn, group_id, body.rules)
    _put_products(conn, group_id, body.products)
    conn.execute(
        "UPDATE groups SET bookings_types = ? WHERE id = ?", (json.dumps(sorted(set(body.bookings_types))), group_id)
    )
    return get(conn, group_id)


def update(conn: sqlite3.Connection, row: sqlite3.Row, patch: GroupPatch) -> tuple[sqlite3.Row, dict[str, Any]]:
    """Call inside a transaction. Returns the group and what changed, for the audit log."""
    sent = patch.model_dump(exclude_unset=True)
    merged = {c: row[c] for c in COLUMNS} | {k: v for k, v in sent.items() if k in COLUMNS}
    merged = {k: bool(v) if k in ("hold_new_posts", "adult_only") else v for k, v in merged.items()}
    try:  # the same rules as a new group, on the result
        checked = GroupIn(
            **merged,
            rules=sent.get("rules", rules(conn, row["id"])),
            products=sent.get("products", products(conn, row["id"])),
            bookings_types=sent.get("bookings_types", json.loads(row["bookings_types"])),
        )
    except ValidationError as exc:
        wrong = "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in exc.errors()[:3])
        raise ProblemError(422, "validation", "Those settings don't go together", wrong) from exc
    if checked.slug != row["slug"]:
        _check_slug(conn, checked.slug, row["id"])
    after = checked.model_dump(include=set(COLUMNS))
    after = {k: int(v) if isinstance(v, bool) else v for k, v in after.items()}
    changes = {k: [row[k], v] for k, v in after.items() if row[k] != v}
    if changes:
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        conn.execute(
            f"UPDATE groups SET {sets}, updated_at = :at WHERE id = :id", after | {"at": now(), "id": row["id"]}
        )
    if "rules" in sent:
        before_rules = rules(conn, row["id"])
        if before_rules != checked.rules:
            changes["rules"] = [before_rules, checked.rules]
            _put_rules(conn, row["id"], checked.rules)
    if "products" in sent or checked.access != "paid":
        before_products = products(conn, row["id"])
        wanted = [p.model_dump() for p in checked.products]
        if [p["id"] for p in before_products] != [p["id"] for p in wanted]:
            changes["products"] = [before_products, wanted]
        _put_products(conn, row["id"], checked.products)
    if "bookings_types" in sent:
        wanted_types = sorted(set(checked.bookings_types))
        before_types = json.loads(row["bookings_types"])
        if wanted_types != before_types:
            changes["bookings_types"] = [before_types, wanted_types]
            conn.execute("UPDATE groups SET bookings_types = ? WHERE id = ?", (json.dumps(wanted_types), row["id"]))
    return get(conn, row["id"]), changes


def view(conn: sqlite3.Connection, row: sqlite3.Row, base: str = "") -> dict[str, Any]:
    """What the staff app shows. `base` is the community's address, for links."""
    out = {c: row[c] for c in COLUMNS} | {
        "id": row["id"],
        "hold_new_posts": bool(row["hold_new_posts"]),
        "adult_only": bool(row["adult_only"]),
        "cover": f"{base}/m/{row['cover_asset']}/large" if row["cover_asset"] else "",
        "rules": rules(conn, row["id"]),
        "products": products(conn, row["id"]),
        "bookings_types": json.loads(row["bookings_types"]),
        "in_words": describe(row["access"], row["visibility"]),
        "suspended": bool(row["suspended_at"]),
        "suspended_why": row["suspended_why"],
        "url": f"{base}/{row['slug']}" if base else "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    return out | counts(conn, row["id"])
