"""Time: in the account's time zone (what "today" means for digests), and moments as UTC text."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo


def zone(conn: sqlite3.Connection) -> ZoneInfo:
    from .api.settings import general

    try:
        return ZoneInfo(general(conn).timezone)
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def utcnow() -> datetime:
    return datetime.now(UTC)


def local_now(conn: sqlite3.Connection, moment: datetime | None = None) -> datetime:
    return (moment or utcnow()).astimezone(zone(conn))


def today(conn: sqlite3.Connection, moment: datetime | None = None) -> date:
    return local_now(conn, moment).date()


def to_utc_iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def utc_in(**delta: float) -> str:
    """A moment from now (or before, with negative values) as UTC text: utc_in(days=-30)."""
    return to_utc_iso(utcnow() + timedelta(**delta))
