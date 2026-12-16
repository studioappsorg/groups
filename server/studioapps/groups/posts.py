"""Posts, comments, likes and mentions (design §6.1, §6.2), and what's held back for a host (§8).

- **Video:** a YouTube or Vimeo link (in the Video link box, or anywhere in the text) becomes a
  player inside the post, loaded only when someone presses play. YouTube plays from
  youtube-nocookie.com. Its picture is fetched once by the server and kept with the post, so a
  page makes no request to YouTube or Vimeo before play. One player per post; any other video
  links show as ordinary link previews, and comments only ever show link previews.
- **Link previews** are read on the server, through the network guard (netguard.py), kept for a
  week, and never stop a post being saved: a page that can't be read just has no preview.
- **Mentions:** `@[Name](person id)` (what the composer inserts), or `@name` for someone in the
  group whose name, without spaces, is that.
- **Held for a host:** a new member's first posts or comments (the group's hold setting), anything
  with a blocked word, and links in a new member's first post. Held content is seen only by its
  author and the group's hosts.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from . import media, netguard
from .clock import utc_in
from .config import Place
from .db import now
from .errors import ProblemError
from .ids import new_id

MAX_BODY = 10_000
MAX_COMMENT = 4_000
MAX_PICTURES = 10
PREVIEW_DAYS = 7

# Tests replace this to answer for other sites.
transport: httpx.BaseTransport | None = None

URL = re.compile(r"https?://[^\s<>()\[\]\"']+[^\s<>()\[\]\"'.,;:!?]")
_YOUTUBE = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)
_VIMEO = re.compile(
    r"^https?://(?:www\.)?(?:vimeo\.com/(?:channels/[^/]+/|video/)?|player\.vimeo\.com/video/)(\d{5,12})(?:/([0-9a-f]{6,20}))?"
)
MENTION = re.compile(r"@\[([^\]\n]{1,80})\]\((cus_[A-Za-z0-9]{1,40})\)|(?<![\w@])@([A-Za-z0-9_.-]{2,40})")


# ------------------------------------------------------------------------------------------
# Video


@dataclass
class Embed:
    provider: str
    id: str
    hash: str = ""
    url: str = ""
    title: str = ""
    thumbnail: str = ""
    """A media id: the picture kept with the post."""

    @property
    def player(self) -> str:
        if self.provider == "youtube":
            return f"https://www.youtube-nocookie.com/embed/{self.id}?autoplay=1&rel=0"
        h = f"h={self.hash}&" if self.hash else ""
        return f"https://player.vimeo.com/video/{self.id}?{h}autoplay=1&dnt=1"

    def as_json(self) -> str:
        return json.dumps(
            {"provider": self.provider, "id": self.id, "hash": self.hash, "url": self.url, "title": self.title,
             "thumbnail": self.thumbnail},
        )  # fmt: skip


def video_of(url: str) -> Embed | None:
    url = url.strip()
    if m := _YOUTUBE.match(url):
        return Embed("youtube", m.group(1), url=url)
    if m := _VIMEO.match(url):
        found = Embed("vimeo", m.group(1), m.group(2) or "", url=url)
        if not found.hash:
            found.hash = (parse_qs(urlsplit(url).query).get("h") or [""])[0][:20]
        if not re.fullmatch(r"[0-9a-f]*", found.hash):
            found.hash = ""
        return found
    return None


def embed_of(raw: str) -> Embed | None:
    if not raw:
        return None
    data = json.loads(raw)
    return Embed(**data)


def _video_details(conn: sqlite3.Connection, where: Place, found: Embed, post_id: str, by: str) -> None:
    """The video's title and picture, fetched once now (so readers never ask YouTube or Vimeo)."""
    picture_url = ""
    try:
        if found.provider == "youtube":
            data = _get_json(
                f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={found.id}"
            )
            picture_url = f"https://i.ytimg.com/vi/{found.id}/hqdefault.jpg"
        else:
            data = _get_json(f"https://vimeo.com/api/oembed.json?url={found.url}")
            picture_url = str(data.get("thumbnail_url") or "")
        found.title = str(data.get("title") or "")[:200]
        if picture_url:
            raw = _get_bytes(picture_url, media.MAX_PICTURE)
            row = media.save_picture(conn, where, media.Upload("video.jpg", "image/jpeg", raw), "post", post_id, by)
            found.thumbnail = row["id"]
    except (httpx.HTTPError, netguard.BlockedAddress, ProblemError, ValueError):
        pass  # the player still works; it just shows a plain button


# ------------------------------------------------------------------------------------------
# Link previews


class _Meta(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:title", "og:description", "og:image", "og:site_name", "description", "twitter:image"):
                self.meta.setdefault(key, a.get("content", "").strip())
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and len(self.title) < 300:
            self.title += data


def _client() -> httpx.Client:
    return httpx.Client(
        transport=transport or netguard.guarded_transport(), timeout=5, follow_redirects=False, trust_env=False,
        headers={"User-Agent": "Mozilla/5.0 (compatible; StudioAppsGroups/1; link preview)"},
    )  # fmt: skip


def _get(url: str, limit: int) -> httpx.Response:
    """GET, following up to 3 redirects, each checked by the network guard."""
    with _client() as client:
        for _ in range(4):
            if not url.startswith("https://") and not url.startswith("http://"):
                raise ValueError("not a web address")
            if transport is None:
                netguard.check_resolved(url)
            with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise ValueError(f"answered {r.status_code}")
                chunks, size = [], 0
                for chunk in r.iter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > limit:
                        break
                return httpx.Response(200, headers=r.headers, content=b"".join(chunks)[:limit], request=r.request)
    raise ValueError("too many redirects")


def _get_json(url: str) -> dict[str, Any]:
    data = json.loads(_get(url, 200_000).content)
    return data if isinstance(data, dict) else {}


def _get_bytes(url: str, limit: int) -> bytes:
    return _get(url, limit).content


def preview(conn: sqlite3.Connection, url: str) -> dict[str, str]:
    """The page's title, description, picture and site name, or {} if it can't be read."""
    row = conn.execute("SELECT data, fetched_at FROM link_previews WHERE url = ?", (url,)).fetchone()
    if row is not None and row["fetched_at"] > utc_in(days=-PREVIEW_DAYS):
        cached: dict[str, str] = json.loads(row["data"])
        return cached
    data: dict[str, str] = {}
    try:
        r = _get(url, 1_000_000)
        if "html" in r.headers.get("content-type", ""):
            parser = _Meta()
            parser.feed(r.content.decode(r.encoding or "utf-8", "replace"))
            m = parser.meta
            title = (m.get("og:title") or parser.title).strip()
            if title:
                image = m.get("og:image") or m.get("twitter:image") or ""
                image = urljoin(url, image) if image else ""
                data = {
                    "url": url,
                    "title": " ".join(title.split())[:200],
                    "description": " ".join((m.get("og:description") or m.get("description") or "").split())[:300],
                    "image": image if image.startswith("https://") and video_of(url) is None else "",
                    "site": (m.get("og:site_name") or urlsplit(url).hostname or "")[:100],
                }
    except (httpx.HTTPError, netguard.BlockedAddress, ValueError, UnicodeError):
        data = {}
    conn.execute(
        "INSERT INTO link_previews (url, data, fetched_at) VALUES (?, ?, ?)"
        " ON CONFLICT (url) DO UPDATE SET data = excluded.data, fetched_at = excluded.fetched_at",
        (url, json.dumps(data), now()),
    )
    return data


def keep_picture(conn: sqlite3.Connection, where: Place, found: dict[str, str], post_id: str, by: str) -> str:
    """A preview's picture, fetched once now and kept with the post, so readers never load
    anything from the linked site. Returns the preview as stored (without the outside address)."""
    image = found.pop("image", "")
    if image:
        try:
            raw = _get_bytes(image, media.MAX_PICTURE)
            row = media.save_picture(conn, where, media.Upload("preview.jpg", "image/jpeg", raw), "post", post_id, by)
            conn.execute("UPDATE media SET position = -1 WHERE id = ?", (row["id"],))
            found["picture"] = row["id"]
        except (httpx.HTTPError, netguard.BlockedAddress, ProblemError, ValueError):
            pass  # shown without a picture
    return json.dumps(found) if found else ""


# ------------------------------------------------------------------------------------------
# Mentions


def mentioned(conn: sqlite3.Connection, group_id: str, body: str) -> list[str]:
    """The people mentioned in a post or comment who are in the group."""
    found: list[str] = []
    handles: dict[str, str] | None = None
    for m in MENTION.finditer(body):
        person_id = m.group(2)
        if person_id is None:
            if handles is None:
                handles = {}
                for r in conn.execute(
                    "SELECT p.id, p.name FROM people p JOIN memberships m ON m.person_id = p.id"
                    " WHERE m.group_id = ? AND m.status IN ('active', 'muted') AND p.deleted_at IS NULL",
                    (group_id,),
                ):
                    full = re.sub(r"\s+", "", r["name"]).lower()
                    first = (r["name"].split() or [""])[0].lower()
                    handles.setdefault(full, r["id"])
                    handles[first] = "" if first in handles and handles[first] != r["id"] else r["id"]
            person_id = handles.get(m.group(3).lower(), "")
        if person_id and person_id not in found:
            in_group = conn.execute(
                "SELECT 1 FROM memberships WHERE group_id = ? AND person_id = ? AND status IN ('active', 'muted')",
                (group_id, person_id),
            ).fetchone()
            if in_group:
                found.append(person_id)
    return found[:20]


def for_display(body: str) -> str:
    """What's rendered: `@[Sam Lee](cus_…)` shows as a bold @Sam Lee."""
    return MENTION.sub(lambda m: f"**@{m.group(1)}**" if m.group(1) else m.group(0), body)


# ------------------------------------------------------------------------------------------
# Held for a host


def blocked_word(conn: sqlite3.Connection, group_id: str, text: str) -> str:
    lowered = f" {' '.join(text.lower().split())} "
    for r in conn.execute("SELECT phrase FROM blocked_words WHERE group_id IS NULL OR group_id = ?", (group_id,)):
        phrase = " ".join(r["phrase"].lower().split())
        if phrase and re.search(rf"(?<![\w]){re.escape(phrase)}(?![\w])", lowered):
            return str(r["phrase"])
    return ""


def held(
    conn: sqlite3.Connection, group: sqlite3.Row, membership_row: sqlite3.Row | None, host: bool, text: str,
    first_post: bool = False,
) -> bool:  # fmt: skip
    if host:
        return False
    if blocked_word(conn, group["id"], text):
        return True
    approved = membership_row["posts_approved"] if membership_row is not None else 0
    new_member = approved < group["hold_count"]
    if group["hold_new_posts"] and new_member:
        return True
    return first_post and new_member and bool(URL.search(text))


# ------------------------------------------------------------------------------------------
# Writing


@dataclass
class Draft:
    body: str = ""
    video_url: str = ""
    pictures: list[media.Upload] = field(default_factory=list)
    file: media.Upload | None = None
    lesson: dict[str, str] | None = None


def create_post(
    conn: sqlite3.Connection, where: Place, group: sqlite3.Row, author: sqlite3.Row,
    membership_row: sqlite3.Row | None, host: bool, draft: Draft,
) -> sqlite3.Row:  # fmt: skip
    """Call inside a transaction."""
    body = draft.body.strip()
    if len(body) > MAX_BODY:
        raise ProblemError(422, "too-long", "That post is too long", f"Posts can be up to {MAX_BODY:,} characters.")
    if not (body or draft.pictures or draft.video_url.strip() or draft.file or draft.lesson):
        raise ProblemError(422, "empty", "Write something first")
    if len(draft.pictures) > MAX_PICTURES:
        raise ProblemError(422, "too-many", f"Up to {MAX_PICTURES} pictures in a post")
    post_id = new_id("post")
    links = [u for u in URL.findall(body)]
    video = video_of(draft.video_url) if draft.video_url.strip() else None
    if draft.video_url.strip() and video is None:
        raise ProblemError(422, "not-a-video", "That isn't a YouTube or Vimeo link")
    if video is None:
        video = next((v for v in (video_of(u) for u in links) if v), None)
    first = (
        conn.execute(
            "SELECT COUNT(*) FROM posts WHERE group_id = ? AND author_id = ?", (group["id"], author["id"])
        ).fetchone()[0]
        == 0
    )
    status = "held" if held(conn, group, membership_row, host, body + " " + draft.video_url, first) else "published"
    link_preview: dict[str, str] = {}
    for u in links:
        if video is not None and video_of(u) is not None and video_of(u).id == video.id:  # type: ignore[union-attr]
            continue
        link_preview = preview(conn, u)
        if link_preview:
            break
    conn.execute(
        "INSERT INTO posts (id, group_id, author_id, as_host, body, status, link_preview, lesson_ref, activity_at,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (post_id, group["id"], author["id"], int(host), body, status, "",
         json.dumps(draft.lesson) if draft.lesson else "", now(), now()),
    )  # fmt: skip
    if link_preview:
        stored = keep_picture(conn, where, dict(link_preview), post_id, author["id"])
        conn.execute("UPDATE posts SET link_preview = ? WHERE id = ?", (stored, post_id))
    if video is not None:
        _video_details(conn, where, video, post_id, author["id"])
        conn.execute("UPDATE posts SET embed = ? WHERE id = ?", (video.as_json(), post_id))
    for n, picture in enumerate(draft.pictures):
        row = media.save_picture(conn, where, picture, "post", post_id, author["id"])
        conn.execute("UPDATE media SET position = ? WHERE id = ?", (n + 1, row["id"]))
    if draft.file is not None:
        row = media.save_file(conn, where, draft.file, "post", post_id, author["id"])
        conn.execute("UPDATE media SET position = 100 WHERE id = ?", (row["id"],))
    _mentions(conn, "post", post_id, group["id"], body)
    if status == "published":
        index(conn, "post", post_id, group["id"], body)
    found: sqlite3.Row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    return found


def edit_post(conn: sqlite3.Connection, post: sqlite3.Row, body: str) -> None:
    body = body.strip()
    if len(body) > MAX_BODY:
        raise ProblemError(422, "too-long", "That post is too long")
    conn.execute("UPDATE posts SET body = ?, edited_at = ? WHERE id = ?", (body, now(), post["id"]))
    conn.execute("DELETE FROM mentions WHERE target_type = 'post' AND target_id = ?", (post["id"],))
    _mentions(conn, "post", post["id"], post["group_id"], body)
    unindex(conn, "post", post["id"])
    if post["status"] == "published":
        index(conn, "post", post["id"], post["group_id"], body)


def create_comment(
    conn: sqlite3.Connection, post: sqlite3.Row, group: sqlite3.Row, author: sqlite3.Row,
    membership_row: sqlite3.Row | None, host: bool, body: str, parent_id: str = "", where: Place | None = None,
) -> sqlite3.Row:  # fmt: skip
    """Call inside a transaction. A reply to a reply becomes a reply to its comment (one level)."""
    body = body.strip()
    if not body:
        raise ProblemError(422, "empty", "Write something first")
    if len(body) > MAX_COMMENT:
        raise ProblemError(
            422, "too-long", "That comment is too long", f"Comments can be up to {MAX_COMMENT:,} characters."
        )
    parent: sqlite3.Row | None = None
    if parent_id:
        parent = conn.execute(
            "SELECT * FROM comments WHERE id = ? AND post_id = ? AND status = 'published'", (parent_id, post["id"])
        ).fetchone()
        if parent is None:
            raise ProblemError(404, "not-found", "That comment has gone")
        if parent["parent_id"]:
            parent = conn.execute("SELECT * FROM comments WHERE id = ?", (parent["parent_id"],)).fetchone()
    status = "held" if held(conn, group, membership_row, host, body) else "published"
    link_preview: dict[str, str] = {}
    for u in URL.findall(body):
        link_preview = preview(conn, u)
        if link_preview:
            break
    comment_id = new_id("comment")
    conn.execute(
        "INSERT INTO comments (id, post_id, parent_id, author_id, as_host, body, link_preview, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (comment_id, post["id"], parent["id"] if parent else None, author["id"], int(host), body,
         "", status, now()),
    )  # fmt: skip
    if link_preview:
        shown = dict(link_preview)
        stored = (
            keep_picture(conn, where, shown, post["id"], author["id"])
            if where
            else json.dumps({k: v for k, v in shown.items() if k != "image"})
        )
        conn.execute("UPDATE comments SET link_preview = ? WHERE id = ?", (stored, comment_id))
    if status == "published":
        recount(conn, post["id"])
        conn.execute("UPDATE posts SET activity_at = ? WHERE id = ?", (now(), post["id"]))
        index(conn, "comment", comment_id, group["id"], body)
    _mentions(conn, "comment", comment_id, group["id"], body)
    found: sqlite3.Row = conn.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
    return found


def edit_comment(conn: sqlite3.Connection, comment: sqlite3.Row, group_id: str, body: str) -> None:
    body = body.strip()
    if not body or len(body) > MAX_COMMENT:
        raise ProblemError(422, "bad-comment", "A comment needs some words (and not too many)")
    conn.execute("UPDATE comments SET body = ?, edited_at = ? WHERE id = ?", (body, now(), comment["id"]))
    conn.execute("DELETE FROM mentions WHERE target_type = 'comment' AND target_id = ?", (comment["id"],))
    _mentions(conn, "comment", comment["id"], group_id, body)
    unindex(conn, "comment", comment["id"])
    if comment["status"] == "published":
        index(conn, "comment", comment["id"], group_id, body)


def remove(conn: sqlite3.Connection, kind: str, row: sqlite3.Row, by: str) -> None:
    """Hidden at once, kept 30 days in case it was a mistake, then purged (design §8)."""
    table = "posts" if kind == "post" else "comments"
    conn.execute(
        f"UPDATE {table} SET status = 'removed', removed_at = ?, removed_by = ? WHERE id = ?", (now(), by, row["id"])
    )
    unindex(conn, kind, row["id"])
    if kind == "comment":
        recount(conn, row["post_id"])


def restore(conn: sqlite3.Connection, kind: str, row: sqlite3.Row, group_id: str) -> None:
    table = "posts" if kind == "post" else "comments"
    conn.execute(
        f"UPDATE {table} SET status = 'published', removed_at = NULL, removed_by = NULL WHERE id = ?", (row["id"],)
    )
    index(conn, kind, row["id"], group_id, row["body"])
    if kind == "comment":
        recount(conn, row["post_id"])


def publish(conn: sqlite3.Connection, kind: str, row: sqlite3.Row, group_id: str) -> None:
    """A held post or comment approved by a host. Its author has one more post approved."""
    table = "posts" if kind == "post" else "comments"
    conn.execute(f"UPDATE {table} SET status = 'published' WHERE id = ?", (row["id"],))
    conn.execute(
        "UPDATE memberships SET posts_approved = posts_approved + 1 WHERE group_id = ? AND person_id = ?",
        (group_id, row["author_id"]),
    )
    index(conn, kind, row["id"], group_id, row["body"])
    if kind == "comment":
        recount(conn, row["post_id"])
        conn.execute("UPDATE posts SET activity_at = ? WHERE id = ?", (now(), row["post_id"]))


def recount(conn: sqlite3.Connection, post_id: str) -> None:
    conn.execute(
        "UPDATE posts SET comment_count = (SELECT COUNT(*) FROM comments WHERE post_id = ? AND status = 'published')"
        " WHERE id = ?",
        (post_id, post_id),
    )


def counted_published(conn: sqlite3.Connection, group_id: str, person_id: str) -> None:
    """A post or comment that went straight up counts towards the new-member hold."""
    conn.execute(
        "UPDATE memberships SET posts_approved = posts_approved + 1 WHERE group_id = ? AND person_id = ?",
        (group_id, person_id),
    )


def like(conn: sqlite3.Connection, kind: str, target_id: str, person_id: str) -> tuple[bool, int]:
    """Like it, or take the like back. Returns (liked now, how many likes)."""
    table = "posts" if kind == "post" else "comments"
    gone = conn.execute(
        "DELETE FROM reactions WHERE target_type = ? AND target_id = ? AND person_id = ?", (kind, target_id, person_id)
    ).rowcount
    if not gone:
        conn.execute(
            "INSERT INTO reactions (target_type, target_id, person_id, kind, created_at) VALUES (?, ?, ?, 'like', ?)",
            (kind, target_id, person_id, now()),
        )
    conn.execute(
        f"UPDATE {table} SET like_count = (SELECT COUNT(*) FROM reactions WHERE target_type = ? AND target_id = ?)"
        " WHERE id = ?",
        (kind, target_id, target_id),
    )
    count = conn.execute(f"SELECT like_count FROM {table} WHERE id = ?", (target_id,)).fetchone()[0]
    return not gone, int(count)


def _mentions(conn: sqlite3.Connection, kind: str, target_id: str, group_id: str, body: str) -> None:
    for person_id in mentioned(conn, group_id, body):
        conn.execute(
            "INSERT OR IGNORE INTO mentions (target_type, target_id, person_id) VALUES (?, ?, ?)",
            (kind, target_id, person_id),
        )


def index(conn: sqlite3.Connection, kind: str, ref: str, group_id: str, body: str) -> None:
    conn.execute(
        "INSERT INTO search (body, kind, ref, group_id) VALUES (?, ?, ?, ?)", (for_display(body), kind, ref, group_id)
    )


def unindex(conn: sqlite3.Connection, kind: str, ref: str) -> None:
    conn.execute("DELETE FROM search WHERE kind = ? AND ref = ?", (kind, ref))


def slug_of(body: str) -> str:
    """The words in a post's address: /posts/<id>-<these-words>."""
    words = re.sub(r"[^a-z0-9]+", "-", for_display(body).lower().replace("*", "")).strip("-")
    return "-".join(words.split("-")[:8])[:60]
