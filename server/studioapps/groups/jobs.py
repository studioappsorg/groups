"""Importing this registers every background job with the worker."""

from __future__ import annotations

from . import bookings_link, cleanup, hubevents, mailout, members_link, notify
from .worker import JOBS

__all__ = ["JOBS", "bookings_link", "cleanup", "hubevents", "mailout", "members_link", "notify"]
