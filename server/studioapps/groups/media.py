"""Pictures and files: group covers, pictures and files in posts, and people's pictures.

Uploads come through the server (they're small: pictures up to 10 MB, files up to 25 MB) and are
kept where the account keeps files (storage.py: Cloudflare R2, or this server's disk). Pictures are
checked by opening them, turned the right way up, stripped of their EXIF (camera, place), and kept
as two sizes: `large` (at most 1600 pixels across) and `small` (480), both WebP. No video files are
kept: videos are YouTube or Vimeo links (design §6.1).

Each item belongs to something (`owner_type`, `owner_id`): a group's cover, a post, a person. Who
may see it is decided by what it belongs to (access.py), never by knowing its address.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from . import storage
from .config import Place
from .db import now
from .errors import ProblemError
from .ids import new_id

MAX_PICTURE = 10 << 20
MAX_FILE = 25 << 20
SIZES = {"large": 1600, "small": 480}
PICTURES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif"}
FILES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/csv": "csv",
    "application/zip": "zip",
    "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.ms-excel": "xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.ms-powerpoint": "ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "image/jpeg": "jpg",
    "image/png": "png",
}
Image.MAX_IMAGE_PIXELS = 60_000_000  # a 60-megapixel photo; larger is refused rather than opened


@dataclass(frozen=True)
class Upload:
    filename: str
    content_type: str
    data: bytes


def clean_name(filename: str) -> str:
    name = re.sub(r"[\x00-\x1f/\\]", "", filename or "").strip()[:150]
    return name or "file"


def save_picture(
    conn: sqlite3.Connection, where: Place, upload: Upload, owner_type: str, owner_id: str, created_by: str
) -> sqlite3.Row:
    """Call inside a transaction."""
    if len(upload.data) > MAX_PICTURE:
        raise ProblemError(413, "too-big", "That picture is too big", "Pictures can be up to 10 MB.")
    try:
        with Image.open(io.BytesIO(upload.data)) as opened:
            opened.verify()
        with Image.open(io.BytesIO(upload.data)) as opened:
            picture = ImageOps.exif_transpose(opened)
            picture = picture.convert("RGBA" if picture.mode in ("RGBA", "LA", "P") else "RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ProblemError(
            422, "not-a-picture", "That isn't a picture Groups can use", "Use a JPEG, PNG, WebP or GIF."
        ) from exc
    media_id = new_id("media")
    stored: dict[str, Any] = {}
    width, height = picture.size
    for size, longest in SIZES.items():
        copy = picture.copy()
        copy.thumbnail((longest, longest))
        out = io.BytesIO()
        copy.save(out, "WEBP", quality=82, method=4)
        at = storage.new_key(conn, where, f"{media_id}-{size}")
        storage.put(conn, where, at, out.getvalue())
        stored[size] = {"key": at.key, "storage": at.storage, "width": copy.width, "height": copy.height}
    conn.execute(
        "INSERT INTO media (id, kind, filename, content_type, size, width, height, variants, owner_type, owner_id,"
        " created_by, created_at) VALUES (?, 'image', ?, 'image/webp', ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            media_id, clean_name(upload.filename), len(upload.data), width, height, json.dumps(stored),
            owner_type, owner_id, created_by, now(),
        ),
    )  # fmt: skip
    row: sqlite3.Row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    return row


def save_file(
    conn: sqlite3.Connection, where: Place, upload: Upload, owner_type: str, owner_id: str, created_by: str
) -> sqlite3.Row:
    """Call inside a transaction."""
    if len(upload.data) > MAX_FILE:
        raise ProblemError(413, "too-big", "That file is too big", "Files can be up to 25 MB.")
    kind = upload.content_type.split(";")[0].strip().lower()
    if kind not in FILES:
        raise ProblemError(
            422, "file-type", "Groups can't share that kind of file",
            "Share PDFs, documents, spreadsheets, slides, text, audio or zip files.",
        )  # fmt: skip
    media_id = new_id("media")
    at = storage.new_key(conn, where, media_id)
    storage.put(conn, where, at, upload.data)
    stored = {"file": {"key": at.key, "storage": at.storage}}
    conn.execute(
        "INSERT INTO media (id, kind, filename, content_type, size, width, height, variants, owner_type, owner_id,"
        " created_by, created_at) VALUES (?, 'file', ?, ?, ?, 0, 0, ?, ?, ?, ?, ?)",
        (media_id, clean_name(upload.filename), kind, len(upload.data), json.dumps(stored), owner_type, owner_id,
         created_by, now()),
    )  # fmt: skip
    row: sqlite3.Row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    return row


def variant(row: sqlite3.Row, size: str) -> storage.Stored:
    stored = json.loads(row["variants"])
    pick = stored.get(size) or stored.get("large") or stored.get("file")
    if not pick:
        raise ProblemError(404, "not-found", "No such file")
    return storage.Stored(pick["storage"], pick["key"])


def get(conn: sqlite3.Connection, media_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM media WHERE id = ? AND deleted_at IS NULL", (media_id,)
    ).fetchone()
    return row


def remove(conn: sqlite3.Connection, where: Place, row: sqlite3.Row) -> None:
    """Gone from storage at once (call inside a transaction)."""
    for pick in json.loads(row["variants"]).values():
        # Gone already, or the storage settings changed: the row still goes.
        with contextlib.suppress(ProblemError):
            storage.delete(conn, where, storage.Stored(pick["storage"], pick["key"]))
    conn.execute("UPDATE media SET deleted_at = ? WHERE id = ?", (now(), row["id"]))


def view(row: sqlite3.Row, base: str) -> dict[str, Any]:
    """What a page or the staff app shows. `base` is where /m/ is served."""
    out: dict[str, Any] = {"id": row["id"], "kind": row["kind"], "filename": row["filename"], "size": row["size"]}
    if row["kind"] == "image":
        stored = json.loads(row["variants"])
        out |= {
            "width": stored["large"]["width"],
            "height": stored["large"]["height"],
            "url": f"{base}/m/{row['id']}/large",
            "small": f"{base}/m/{row['id']}/small",
        }
    else:
        out |= {"url": f"{base}/m/{row['id']}/file", "content_type": row["content_type"]}
    return out
