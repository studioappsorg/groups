"""0.12 Hosted & compliance: reports for staff and Studio Apps support, and suspended groups."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.groups.config import Settings

from .conftest import account_db, login, outbox, sign_up
from .test_community import make_group, other


@pytest.fixture
def staff(client: TestClient) -> dict[str, str]:
    """The owner, signed in to the staff app."""
    return {"X-CSRF-Token": login(client)}


def reported_comment(client: TestClient, settings: Settings, escalate: bool) -> tuple[str, str]:
    """Nina posts, Ray reports her comment; returns (post id, comment id)."""
    conn = account_db(settings)
    with other(settings) as nina_browser:
        nina = sign_up(nina_browser, settings, email="nina@example.com", name="Nina")
        nina_browser.post("/g/morning-flow/posts", data={"csrf": nina, "body": "Hello all"})
        post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
        nina_browser.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": nina, "body": "Buy cheap pills"})
    bad = conn.execute("SELECT id FROM comments").fetchone()["id"]
    with other(settings) as reporter:
        ray = sign_up(reporter, settings, email="ray@example.com", name="Ray")
        data = {"csrf": ray, "reason": "spam", "note": "Spam again"} | ({"escalate": "yes"} if escalate else {})
        reporter.post(f"/g/morning-flow/report/comment/{bad}", data=data)
    return post_id, bad


def test_staff_see_reports_with_the_thread_and_remove_them(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    _, bad = reported_comment(client, settings, escalate=False)
    found = client.get("/api/v1/reports", headers=staff).json()["data"]
    assert len(found) == 1
    report = found[0]
    assert report["reason"] == "spam" and report["item"]["body"] == "Buy cheap pills"
    assert report["post"]["body"] == "Hello all" and report["thread"][0]["author"] == "Nina"
    assert report["reporter"] == "Ray" and not report["escalated"]
    # The group's page counts it as waiting.
    group = client.get("/api/v1/groups/morning-flow", headers=staff).json()
    assert group["reports"] == 1
    r = client.post(f"/api/v1/reports/{report['id']}", json={"action": "remove"}, headers=staff)
    assert r.status_code == 200 and r.json()["status"] == "removed"
    conn = account_db(settings)
    assert conn.execute("SELECT status FROM comments WHERE id = ?", (bad,)).fetchone()[0] == "removed"
    log = conn.execute("SELECT actor_name, actor_kind, action FROM mod_actions").fetchall()
    assert [tuple(x) for x in log] == [("Owner", "staff", "removed")]
    assert client.get("/api/v1/reports", headers=staff).json()["data"] == []
    again = client.post(f"/api/v1/reports/{report['id']}", json={"action": "dismiss"}, headers=staff)
    assert again.status_code == 409


def test_studio_apps_support_is_told_and_acts_as_studio_apps(
    client: TestClient, settings: Settings, staff: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GROUPS_SUPPORT_EMAIL", "owner@example.com")  # the owner stands in for support here
    make_group(client, staff)
    reported_comment(client, settings, escalate=True)
    told = [m for m in outbox(settings) if m["to"] == "owner@example.com" and "Reported to Studio Apps" in m["subject"]]
    assert len(told) == 1 and "Spam again" in told[0]["text"]
    found = client.get("/api/v1/reports?escalated=true", headers=staff).json()["data"]
    assert len(found) == 1 and found[0]["escalated"]
    client.post(f"/api/v1/reports/{found[0]['id']}", json={"action": "remove", "note": "Spam"}, headers=staff)
    group_id = found[0]["group"]["id"]
    r = client.post(f"/api/v1/groups/{group_id}/suspend", json={"why": "Repeated spam"}, headers=staff)
    assert r.status_code == 200 and r.json()["suspended"]
    conn = account_db(settings)
    log = [tuple(x) for x in conn.execute("SELECT actor_name, actor_kind, action FROM mod_actions ORDER BY rowid")]
    assert log == [("Studio Apps", "studioapps", "removed"), ("Studio Apps", "studioapps", "suspended")]
    # Only Studio Apps can bring back a group it suspended.
    monkeypatch.setenv("GROUPS_SUPPORT_EMAIL", "support@getstudioapps.com")
    refused = client.post(f"/api/v1/groups/{group_id}/restore", headers=staff)
    assert refused.status_code == 403
    monkeypatch.setenv("GROUPS_SUPPORT_EMAIL", "owner@example.com")
    assert client.post(f"/api/v1/groups/{group_id}/restore", headers=staff).json()["suspended"] is False


def test_a_suspended_group_is_not_found_except_by_staff(client: TestClient, settings: Settings, staff: Any) -> None:
    group = make_group(client, staff)
    with other(settings) as guest:
        assert guest.get("/g/morning-flow").status_code == 200
        r = client.post(f"/api/v1/groups/{group['id']}/suspend", json={"why": "Under review"}, headers=staff)
        assert r.status_code == 200
        assert guest.get("/g/morning-flow").status_code == 404
        assert "Morning Flow" not in guest.get("/g/").text
        sign_up(guest, settings, email="nina@example.com", name="Nina")
        assert guest.get("/g/morning-flow").status_code == 404
    with other(settings) as host:
        sign_up(host, settings, email="owner@example.com", name="Olive")
        page = host.get("/g/morning-flow")
        assert page.status_code == 200 and "This group is suspended" in page.text
    client.post(f"/api/v1/groups/{group['id']}/restore", headers=staff)
    with other(settings) as guest:
        assert guest.get("/g/morning-flow").status_code == 200
