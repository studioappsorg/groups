"""0.8: a group's classes from Bookings appear in its Events, move when Bookings moves them,
go when they're cancelled, and get reminders."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.groups import bookings_link, notify
from studioapps.groups.config import Settings

from .conftest import account_db, login, sign_up


def _at(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@pytest.fixture
def timetable() -> Iterator[dict[str, Any]]:
    """Bookings, as the hub would answer for it."""
    state: dict[str, Any] = {
        "types": [{"id": "typ_flow", "title": "Morning flow"}, {"id": "typ_yin", "title": "Yin"}],
        "sessions": [
            {"id": "ses_1", "type_id": "typ_flow", "title": "Morning flow", "start_utc": _at(20), "end_utc": _at(21),
             "with": "Olive", "room": "Studio 1", "description": "All levels"},
            {"id": "ses_2", "type_id": "typ_yin", "title": "Yin", "start_utc": _at(30), "end_utc": _at(31)},
        ],
    }  # fmt: skip

    def answer(question: str, body: dict[str, Any]) -> dict[str, Any]:
        if question == "classes.types":
            return {"types": state["types"]}
        assert question == "classes.upcoming" and body["days"] == bookings_link.DAYS
        return {"days": {"any": list(state["sessions"])}}

    bookings_link.asker = answer
    yield state
    bookings_link.asker = None


def test_classes_come_in_move_and_go(client: TestClient, settings: Settings, timetable: dict[str, Any]) -> None:
    staff = {"X-CSRF-Token": login(client)}
    assert client.get("/api/v1/groups/bookings-types").json()["data"] == timetable["types"]
    group = client.post("/api/v1/groups", json={"name": "Morning Flow"}, headers=staff).json()
    r = client.patch(f"/api/v1/groups/{group['id']}", json={"bookings_types": ["typ_flow"]}, headers=staff)
    assert r.json()["bookings_types"] == ["typ_flow"]
    bookings_link.run(settings)
    conn = account_db(settings)
    rows = conn.execute("SELECT * FROM group_events").fetchall()
    assert [(e["external_id"], e["title"], e["location"]) for e in rows] == [
        ("ses_1", "Morning flow", "Studio 1 · with Olive")
    ]
    olive = sign_up(client, settings, email="owner@example.com", name="Olive")
    client.post("/g/morning-flow/join", data={"csrf": olive})
    page = client.get("/g/morning-flow/events").text
    assert "Morning flow" in page and "Class" in page and "Yin" not in page
    assert "Next live session" in client.get("/g/morning-flow").text

    # The reminder a day before arrives.
    assert notify.remind(conn) == 1
    # Moved in Bookings: moved here, and reminded again for the new time.
    timetable["sessions"][0] |= {"start_utc": _at(23), "end_utc": _at(24)}
    bookings_link.run(settings)
    moved = conn.execute("SELECT * FROM group_events").fetchone()
    assert moved["starts_at"] == timetable["sessions"][0]["start_utc"] and moved["reminded_24"] == 0
    assert notify.remind(conn) == 1
    # Cancelled in Bookings: gone from its timetable, cancelled here.
    timetable["sessions"].pop(0)
    bookings_link.run(settings)
    assert conn.execute("SELECT cancelled_at IS NOT NULL FROM group_events").fetchone()[0] == 1
    assert "Cancelled" in client.get("/g/morning-flow/events").text
    conn.close()


def test_nothing_without_the_hub(client: TestClient, settings: Settings) -> None:
    staff = {"X-CSRF-Token": login(client)}
    assert client.get("/api/v1/groups/bookings-types", headers=staff).json()["data"] == []
