"""Removed posts and comments are kept 30 days in case it was a mistake, then purged with their
pictures and files (design §8). Deleted groups go the same way."""

from __future__ import annotations

import logging
import sqlite3

from . import clock, media, tenancy
from .config import Place, Settings
from .db import connect, transaction
from .worker import JOBS, Job

log = logging.getLogger("groups.cleanup")

KEEP_DAYS = 30


def purge(conn: sqlite3.Connection, where: Place) -> int:
    cutoff = clock.utc_in(days=-KEEP_DAYS)
    gone = 0
    with transaction(conn):
        old_groups = [r["id"] for r in conn.execute("SELECT id FROM groups WHERE deleted_at < ?", (cutoff,))]
        post_ids = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM posts WHERE (status = 'removed' AND removed_at < ?) OR group_id IN"
                " (SELECT id FROM groups WHERE deleted_at < ?)",
                (cutoff, cutoff),
            )
        ]
        comment_ids = [
            r["id"]
            for r in conn.execute("SELECT id FROM comments WHERE status = 'removed' AND removed_at < ?", (cutoff,))
        ]
        for post_id in post_ids:
            for m in conn.execute(
                "SELECT * FROM media WHERE owner_type = 'post' AND owner_id = ? AND deleted_at IS NULL", (post_id,)
            ).fetchall():
                media.remove(conn, where, m)
            for c in conn.execute("SELECT id FROM comments WHERE post_id = ?", (post_id,)).fetchall():
                comment_ids.append(c["id"])
            conn.execute("DELETE FROM reactions WHERE target_type = 'post' AND target_id = ?", (post_id,))
            conn.execute("DELETE FROM mentions WHERE target_type = 'post' AND target_id = ?", (post_id,))
            conn.execute("DELETE FROM search WHERE kind = 'post' AND ref = ?", (post_id,))
        for comment_id in comment_ids:
            conn.execute("DELETE FROM reactions WHERE target_type = 'comment' AND target_id = ?", (comment_id,))
            conn.execute("DELETE FROM mentions WHERE target_type = 'comment' AND target_id = ?", (comment_id,))
            conn.execute("DELETE FROM search WHERE kind = 'comment' AND ref = ?", (comment_id,))
            conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        for post_id in post_ids:
            conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        for group_id in old_groups:
            for m in conn.execute(
                "SELECT * FROM media WHERE owner_type = 'cover' AND owner_id = ? AND deleted_at IS NULL", (group_id,)
            ).fetchall():
                media.remove(conn, where, m)
            conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
        conn.execute("DELETE FROM media WHERE deleted_at < ?", (cutoff,))
        gone = len(post_ids) + len(comment_ids)
    return gone


def run(settings: Settings) -> None:
    for where, _ in tenancy.each_account(settings):
        conn = connect(where.database_path)
        try:
            purge(conn, where)
        except Exception:
            log.exception("Cleaning up failed for %s", where.account_id)
        finally:
            conn.close()


JOBS.append(Job("cleanup", 3600, run))
