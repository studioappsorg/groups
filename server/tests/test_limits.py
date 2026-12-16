"""1.0 hardening: limits, and nothing in a group loads from another site."""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from studioapps.groups import limits, netguard, posts
from studioapps.groups.config import Settings

from .conftest import account_db, login, sign_up
from .test_community import make_group, picture


@pytest.fixture
def staff(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": login(client)}


@pytest.fixture
def site() -> Any:
    """A page with a picture, answered here."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "example.org":
            page = (
                '<html><head><meta property="og:title" content="Breathing well">'
                '<meta property="og:image" content="https://cdn.example.org/lungs.jpg"></head></html>'
            )
            return httpx.Response(200, text=page, headers={"content-type": "text/html"})
        if request.url.host == "cdn.example.org":
            return httpx.Response(200, content=picture("green", (800, 600)), headers={"content-type": "image/jpeg"})
        return httpx.Response(404)

    posts.transport = httpx.MockTransport(answer)
    yield
    posts.transport = None


def outside(html: str, base: str = "http://testserver") -> list[str]:
    """Every address the page would load by itself (pictures, scripts, frames, styles)."""
    found = re.findall(r'<(?:img|script|iframe|link)\b[^>]*?(?:src|href)="([^"]+)"', html)
    return [u for u in found if u.startswith(("http://", "https://", "//")) and not u.startswith(base)]


def test_preview_pictures_and_markdown_pictures_never_load_from_elsewhere(
    client: TestClient, settings: Settings, staff: Any, site: Any
) -> None:
    make_group(client, staff)
    sam = sign_up(client, settings)
    body = "Read this https://example.org/tips and look ![a pixel](https://tracker.example.net/p.gif)"
    client.post("/g/morning-flow/posts", data={"csrf": sam, "body": body})
    page = client.get("/g/morning-flow").text
    assert "Breathing well" in page
    assert outside(page) == []
    assert "tracker.example.net/p.gif" in page  # as a link, not a picture
    kept = re.search(r'<img src="(/g/m/[^"]+/small)"', page)
    assert kept, "the preview's picture is kept here"
    assert client.get(kept.group(1)).headers["content-type"] == "image/webp"
    conn = account_db(settings)
    stored = conn.execute("SELECT link_preview FROM posts").fetchone()[0]
    assert "cdn.example.org" not in stored
    # It isn't one of the post's pictures.
    assert page.count('class="grid') == 0


def test_vimeo_hashes_are_only_hex() -> None:
    found = posts.video_of('https://vimeo.com/123456?h=abc"onload=x')
    assert found is not None and found.hash == ""
    assert posts.video_of("https://vimeo.com/123456/abcdef12").hash == "abcdef12"  # type: ignore[union-attr]


def test_link_previews_cant_reach_the_servers_own_network() -> None:
    client = httpx.Client(transport=netguard.guarded_transport(), timeout=2)
    for url in ("http://127.0.0.1:9/", "http://localhost:9/", "http://169.254.169.254/latest", "http://[::1]:9/"):
        with pytest.raises(netguard.BlockedAddress):
            client.get(url)


def test_a_request_bigger_than_any_post_is_refused(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    sam = sign_up(client, settings)
    r = client.post(
        "/g/morning-flow/posts", content=b"x" * 10,
        headers={"Content-Length": str(limits.MAX_COMMUNITY_REQUEST + 1), "Content-Type": "multipart/form-data; boundary=b"},
    )  # fmt: skip
    assert r.status_code == 413
    # Too many files in one form.
    files = [("photos", (f"{n}.png", picture("red", (10, 10)), "image/png")) for n in range(posts.MAX_PICTURES + 3)]
    r = client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "Lots"}, files=files)
    assert r.status_code in (400, 422)
    assert account_db(settings).execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 0


def test_groups_per_account(client: TestClient, staff: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROUPS_MAX_GROUPS", "2")
    make_group(client, staff)
    make_group(client, staff, name="Evening Flow")
    r = client.post("/api/v1/groups", json={"name": "Third"}, headers=staff)
    assert r.status_code == 409 and "Up to 2 groups" in r.text


def test_someone_muted_or_banned_cant_edit_what_they_wrote(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff, hold_new_posts=False)
    sam = sign_up(client, settings)
    client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "Original"})
    conn = account_db(settings)
    post_id = conn.execute("SELECT id FROM posts").fetchone()[0]
    for status in ("muted", "banned"):
        conn.execute("UPDATE memberships SET status = ?", (status,))
        conn.commit()
        r = client.post(f"/g/morning-flow/posts/{post_id}/edit", data={"csrf": sam, "body": "Changed"})
        assert r.status_code in (403, 404), status
    assert conn.execute("SELECT body FROM posts").fetchone()[0] == "Original"
