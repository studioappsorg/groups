"""Links aren't logged, forms can't be forged, pages are locked down, the staff API is closed."""

from __future__ import annotations

import logging
from typing import Any

from fastapi.testclient import TestClient

from studioapps.groups.cli import _Redact
from studioapps.groups.config import Settings

from .conftest import sign_up


def test_links_are_not_logged() -> None:
    for path in ("/g/link/SECRET", "/groups/g/invite/SECRET", "/a/acc_1/g/unsubscribe/SECRET", "/g/link/SECRET?x=1"):
        record = logging.LogRecord(
            "uvicorn.access", 20, "", 1, '%s - "%s %s HTTP/%s" %d', ("ip", "GET", path, "1.1", 200), None
        )
        _Redact().filter(record)
        assert "SECRET" not in record.getMessage()
    record = logging.LogRecord("uvicorn.access", 20, "", 1, "%s %s", ("GET", "/g/morning-flow"), None)
    _Redact().filter(record)
    assert "/g/morning-flow" in record.getMessage()


def test_every_change_needs_the_form_token(client: TestClient, settings: Settings, group: Any) -> None:
    group()
    sign_up(client, settings)
    for path in (
        "account/profile",
        "account/emails",
        "account/look",
        "account/delete",
        "morning-flow/posts",
        "morning-flow/join",
        "morning-flow/leave",
        "welcome",
        "signout",
    ):
        for token in ("", "wrong", "ключ"):
            r = client.post(f"/g/{path}", data={"csrf": token, "name": "X", "body": "Hi", "confirm": "delete"})
            assert r.status_code in (403, 422), (path, r.status_code)
    assert client.get("/g/account").status_code == 200


def test_private_pages_ask_for_sign_in(client: TestClient, group: Any) -> None:
    group()
    for path in ("account", "notifications", "morning-flow/invite", "welcome"):
        r = client.get(f"/g/{path}", follow_redirects=False)
        assert r.status_code == 303 and "/g/signin" in r.headers["location"], path


def test_pages_are_locked_down(client: TestClient, group: Any) -> None:
    group()
    h = client.get("/g/signin").headers
    policy = h["content-security-policy"]
    assert "script-src 'self';" in policy and "frame-ancestors 'self'" in policy
    assert "frame-src https://player.vimeo.com https://www.youtube-nocookie.com;" in policy
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"
    assert client.get("/g/nothing-here").status_code == 404


def test_staff_api_is_closed(client: TestClient) -> None:
    """Every staff address but the few for signing in refuses a stranger."""
    open_ones = {
        "/api/v1/health",
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
    }
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    assert len(paths) > 30
    for path, methods in paths.items():
        if path in open_ones:
            continue
        for method in methods:
            r = client.request(method, path.replace("{", "").replace("}", ""), json={})
            assert r.status_code in (401, 422) and (r.status_code == 401 or "auth" in path or method != "get"), (
                method,
                path,
                r.status_code,
            )
