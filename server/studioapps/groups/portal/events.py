"""A group's events (design §6.3): added by hosts here, or brought in from Bookings (0.8, behind
StudioHub). Times show in each reader's own time zone; the online link shows only to members;
"I'm going" is kept here. Reminders go out 24 hours and 1 hour before (events.remind)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Form
from fastapi.responses import Response

from .. import access
from ..db import now, transaction
from ..errors import ProblemError
from ..ids import new_id
from . import C, Csrf, routes
from .pages import open_group
from .posting import log_action


@routes.post("/{slug}/events/{event_id}/going")
def going(ctx: C, slug: str, event_id: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    if not (ctx.viewer.is_member(group["id"]) or ctx.viewer.is_host(group["id"])):
        raise ProblemError(403, "members", "Join the group first")
    event = ctx.conn.execute(
        "SELECT * FROM group_events WHERE id = ? AND group_id = ? AND cancelled_at IS NULL", (event_id, group["id"])
    ).fetchone()
    if event is None:
        raise ProblemError(404, "not-found", "That event has gone")
    with transaction(ctx.conn):
        gone = ctx.conn.execute(
            "DELETE FROM event_rsvps WHERE event_id = ? AND person_id = ?", (event_id, person["id"])
        ).rowcount
        if not gone:
            ctx.conn.execute(
                "INSERT INTO event_rsvps (event_id, person_id, created_at) VALUES (?, ?, ?)",
                (event_id, person["id"], now()),
            )
    return ctx.go(f"/{slug}/events#{event_id}")


@routes.post("/{slug}/events")
def add_event(
    ctx: C, slug: str, csrf: Csrf, title: Annotated[str, Form(min_length=1, max_length=120)],
    day: Annotated[str, Form(pattern=r"^\d{4}-\d{2}-\d{2}$")], start: Annotated[str, Form(pattern=r"^\d{2}:\d{2}$")],
    minutes: Annotated[int, Form(ge=5, le=24 * 60)] = 60, location: Annotated[str, Form(max_length=200)] = "",
    online_url: Annotated[str, Form(max_length=500, pattern=r"^(https://\S+)?$")] = "",
    description: Annotated[str, Form(max_length=4000)] = "",
) -> Response:  # fmt: skip
    """A host adds an event by hand, in their own time zone."""
    group = open_group(ctx, slug)
    ctx.change(csrf)
    if not ctx.viewer.is_host(group["id"]):
        raise ProblemError(403, "hosts", "Only hosts can add events")
    zone: ZoneInfo = ctx.zone
    try:
        begins = datetime.fromisoformat(f"{day}T{start}").replace(tzinfo=zone)
    except ValueError as exc:
        raise ProblemError(422, "bad-time", "That date or time isn't right") from exc
    from datetime import timedelta

    from ..clock import to_utc_iso

    with transaction(ctx.conn):
        event_id = new_id("group_event")
        ctx.conn.execute(
            "INSERT INTO group_events (id, group_id, title, description, starts_at, ends_at, timezone, location,"
            " online_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, group["id"], title.strip(), description.strip(), to_utc_iso(begins),
             to_utc_iso(begins + timedelta(minutes=minutes)), str(zone), location.strip(), online_url, now(), now()),
        )  # fmt: skip
        log_action(ctx, group, "added", "event", event_id, title.strip())
    return ctx.go(f"/{slug}/events#{event_id}")


@routes.post("/{slug}/events/{event_id}/cancel")
def cancel_event(ctx: C, slug: str, event_id: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    ctx.change(csrf)
    if not ctx.viewer.is_host(group["id"]):
        raise ProblemError(403, "hosts", "Only hosts can cancel events")
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE group_events SET cancelled_at = ?, updated_at = ? WHERE id = ? AND group_id = ? AND source = 'manual'",
            (now(), now(), event_id, group["id"]),
        )
        log_action(ctx, group, "cancelled", "event", event_id, "")
    return ctx.go(f"/{slug}/events")


_ = access
