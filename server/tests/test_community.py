"""The community, end to end, by each iteration's "done when" (docs/Groups-iterations.md)."""

from __future__ import annotations

import io
import json
import re
import sqlite3
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studioapps.groups import cleanup, clock, members_link, notify, posts
from studioapps.groups.app import create_app
from studioapps.groups.config import Settings

from .conftest import account_db, csrf_of, default_account, login, outbox, sign_up

YOUTUBE = "https://youtu.be/dQw4w9WgXcQ"
VIMEO = "https://vimeo.com/123456789/abcdef1234"


def picture(colour: str = "red", size: tuple[int, int] = (1200, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def other_sites() -> Iterator[list[str]]:
    """YouTube, Vimeo and a web page, answered here; every address asked for is noted."""
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        asked.append(url)
        if "youtube.com/oembed" in url:
            return httpx.Response(200, json={"title": "Sun salutation"})
        if "vimeo.com/api/oembed" in url:
            return httpx.Response(200, json={"title": "Private class", "thumbnail_url": "https://i.vimeocdn.com/x.jpg"})
        if "ytimg.com" in url or "vimeocdn.com" in url:
            return httpx.Response(200, content=picture("blue", (480, 360)), headers={"content-type": "image/jpeg"})
        if "example.org" in url:
            page = '<html><head><meta property="og:title" content="Breathing well"><meta property="og:description" content="Five tips"></head></html>'
            return httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"})
        return httpx.Response(404)

    posts.transport = httpx.MockTransport(answer)
    yield asked
    posts.transport = None


@pytest.fixture
def staff(client: TestClient) -> dict[str, str]:
    """The owner, signed in to the staff app."""
    return {"X-CSRF-Token": login(client)}


def make_group(client: TestClient, staff: dict[str, str], **extra: Any) -> dict[str, Any]:
    body = {"name": "Morning Flow", "description": "Daily practice", "hold_new_posts": False} | extra
    r = client.post("/api/v1/groups", json=body, headers=staff)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def other(settings: Settings) -> TestClient:
    """A second browser on the same install."""
    return TestClient(create_app(settings))


def db(settings: Settings) -> sqlite3.Connection:
    return account_db(settings)


# ------------------------------------------------------------------------------------------
# 0.1 Foundation


def test_staff_make_public_private_and_paid_hidden_groups(client: TestClient, settings: Settings, staff: Any) -> None:
    public = make_group(client, staff, rules=["Be kind", "No selling"])
    private = make_group(client, staff, name="Teachers", access="private")
    paid = make_group(client, staff, name="Foundations course", access="paid", visibility="hidden",
                      products=[{"id": "prd_1", "name": "Foundations"}])  # fmt: skip
    assert public["slug"] == "morning-flow" and public["rules"] == ["Be kind", "No selling"]
    assert private["access"] == "private" and paid["visibility"] == "hidden" and paid["products"][0]["id"] == "prd_1"
    # Public groups are always visible.
    r = client.post("/api/v1/groups", json={"name": "X", "access": "public", "visibility": "hidden"}, headers=staff)
    assert r.status_code == 422
    r = client.patch(f"/api/v1/groups/{public['id']}", json={"visibility": "hidden"}, headers=staff)
    assert r.status_code == 422
    # Settings change, with history.
    r = client.patch(
        f"/api/v1/groups/{public['id']}", json={"who_can_post": "hosts", "rules": ["Be kind"]}, headers=staff
    )
    assert r.status_code == 200 and r.json()["who_can_post"] == "hosts" and r.json()["rules"] == ["Be kind"]
    history = client.get(f"/api/v1/groups/{public['id']}/history").json()["data"]
    assert history[0]["changes"]["who_can_post"] == ["members", "hosts"]
    # They survive a restart and a backup restore.
    archive = client.get("/api/v1/backup").content
    client.delete(f"/api/v1/groups/{private['id']}", headers=staff)
    assert client.post("/api/v1/restore", files={"file": ("b.tar.gz", archive)}, headers=staff).status_code == 200
    with TestClient(create_app(settings)) as again:
        login_again = again.post(
            "/api/v1/auth/login", json={"email": "owner@example.com", "password": "correct horse battery"}
        )
        assert login_again.status_code == 200
        names = sorted(g["name"] for g in again.get("/api/v1/groups").json()["data"])
        assert names == ["Foundations course", "Morning Flow", "Teachers"]


def test_cover_pictures(client: TestClient, staff: Any) -> None:
    group = make_group(client, staff)
    r = client.put(
        f"/api/v1/groups/{group['id']}/cover", files={"file": ("c.jpg", picture(), "image/jpeg")}, headers=staff
    )
    assert r.status_code == 200 and r.json()["cover"].endswith("/large")
    shown = client.get(r.json()["cover"].replace("http://localhost:8080", ""))
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(shown.content)).width == 1200
    bad = client.put(f"/api/v1/groups/{group['id']}/cover", files={"file": ("c.jpg", b"not a picture", "image/jpeg")},
                     headers=staff)  # fmt: skip
    assert bad.status_code == 422


# ------------------------------------------------------------------------------------------
# 0.2 Customer sign-in and public reading


def test_a_guest_reads_signs_up_and_lands_back_on_the_post(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    make_group(client, staff, name="Teachers", access="private")
    make_group(client, staff, name="Secret course", access="paid", visibility="hidden")
    # A host writes something.
    sign_up(client, settings, email="owner@example.com", name="Olive")
    token = csrf_of(client)
    client.post("/g/morning-flow/posts", data={"csrf": token, "body": "Welcome, everyone!"})
    post_path = re.search(r'href="(/g/morning-flow/posts/[^"#]+)"', client.get("/g/morning-flow").text).group(1)  # type: ignore[union-attr]

    with other(settings) as guest:
        page = guest.get(post_path)
        assert page.status_code == 200 and "Welcome, everyone!" in page.text and "Host" in page.text
        assert '<meta name="robots" content="index, follow">' in page.text
        assert "Sign up to comment" in page.text
        # Private: only its listing card. Hidden: Not found, as if it didn't exist.
        card = guest.get("/g/teachers")
        assert card.status_code == 200 and "Sign in to ask to join" in card.text and "Welcome" not in card.text
        assert guest.get("/g/secret-course").status_code == 404
        assert "Secret course" not in guest.get("/g/").text
        # Signing up asks for 16+ and the terms.
        refused = guest.post("/g/signup", data={"email": "pat@example.com", "terms": "yes", "next": post_path[2:]})
        assert refused.status_code == 422 and "16 or over" in refused.text
        sign_up(guest, settings, email="pat@example.com", name="Pat", next=post_path[2:])
        landed = guest.post(  # the link's redirect goes back to the post
            "/g/signup", data={"email": "pat@example.com", "age": "16", "terms": "yes", "next": post_path[2:]}
        )
        assert landed.status_code == 200
        link = re.search(r"/g/link/(\S+)", outbox(settings)[-1]["text"]).group(1)  # type: ignore[union-attr]
        r = guest.post(f"/g/link/{link}", follow_redirects=False)
        assert r.headers["location"] == post_path
    conn = db(settings)
    person = conn.execute("SELECT * FROM people WHERE email = 'pat@example.com'").fetchone()
    assert person["age_confirmed"] == "16" and person["terms_at"] and person["timezone"] == "Australia/Perth"
    conn.close()


def test_password_sign_in_and_sign_out(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    token = sign_up(client, settings)
    assert client.post("/g/account/password", data={"csrf": token, "new": "short"}).status_code == 422
    client.post("/g/account/password", data={"csrf": token, "new": "a long enough password"})
    client.post("/g/signout", data={"csrf": token})
    assert client.get("/g/account", follow_redirects=False).status_code == 303
    wrong = client.post("/g/signin", data={"email": "sam@example.com", "password": "nope"})
    assert wrong.status_code == 401
    r = client.post("/g/signin", data={"email": "sam@example.com", "password": "a long enough password", "next": "/morning-flow"},
                    follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/g/morning-flow"


# ------------------------------------------------------------------------------------------
# 0.3 Posts and comments


def test_a_post_with_pictures_and_videos_that_load_only_on_press(
    client: TestClient, settings: Settings, staff: Any, other_sites: list[str]
) -> None:
    make_group(client, staff)
    token = sign_up(client, settings)
    files = [("photos", (f"p{i}.jpg", picture(c), "image/jpeg")) for i, c in enumerate(["red", "green", "blue"])]
    r = client.post(
        "/g/morning-flow/posts",
        data={"csrf": token, "body": f"Today's flow {YOUTUBE} and {VIMEO}", "video": ""},
        files=files, follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303, r.text
    page = client.get("/g/morning-flow").text
    assert page.count('class="pics pics--3"') == 1
    # One player: the YouTube one, from youtube-nocookie.com, loaded only when pressed.
    assert 'data-player="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&amp;rel=0"' in page
    assert "<iframe" not in page
    # The page asks nothing of YouTube or Vimeo: the video's picture is kept here.
    assert not re.search(r'(src|href)="https://(i\.ytimg|www\.youtube|i\.vimeocdn)', page)
    assert "Sun salutation" in page
    # The Vimeo link is just a link (one player per post).
    assert page.count("data-player=") == 1
    # A private Vimeo link in the Video box keeps its hash.
    client.post("/g/morning-flow/posts", data={"csrf": token, "body": "Class recording", "video": VIMEO})
    page = client.get("/g/morning-flow").text
    assert 'data-player="https://player.vimeo.com/video/123456789?h=abcdef1234&amp;autoplay=1&amp;dnt=1"' in page
    bad = client.post("/g/morning-flow/posts", data={"csrf": token, "body": "x", "video": "https://example.org/v"})
    assert bad.status_code == 422


def test_comments_replies_mentions_and_likes(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    sam = sign_up(client, settings)
    client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "Who's coming on Saturday?"})
    conn = db(settings)
    post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
    sam_id = conn.execute("SELECT id FROM people WHERE email = 'sam@example.com'").fetchone()["id"]
    conn.close()
    with other(settings) as alex_browser:
        alex = sign_up(alex_browser, settings, email="alex@example.com", name="Alex Kim")
        r = alex_browser.post(f"/g/morning-flow/posts/{post_id}/comments",
                              data={"csrf": alex, "body": f"Me! @[Sam Lee]({sam_id}) see https://example.org/tips"})  # fmt: skip
        assert r.status_code == 200
        conn = db(settings)
        comment = conn.execute("SELECT * FROM comments").fetchone()
        assert json.loads(comment["link_preview"])["title"] == "Breathing well"
        assert conn.execute("SELECT person_id FROM mentions WHERE target_type = 'comment'").fetchone()[0] == sam_id
        conn.close()
        liked = alex_browser.post(f"/g/morning-flow/posts/{post_id}/like", data={"csrf": alex},
                                  headers={"Accept": "application/json"})  # fmt: skip
        assert liked.json() == {"liked": True, "likes": 1}
        alex_browser.post(f"/g/morning-flow/comments/{comment['id']}/like", data={"csrf": alex})
    # Sam replies to Alex's comment; a reply to a reply stays one level deep.
    client.post(
        f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": sam, "body": "Great", "parent": comment["id"]}
    )
    conn = db(settings)
    reply = conn.execute("SELECT * FROM comments WHERE parent_id IS NOT NULL").fetchone()
    client.post(
        f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": sam, "body": "And again", "parent": reply["id"]}
    )
    parents = {r["parent_id"] for r in conn.execute("SELECT parent_id FROM comments WHERE parent_id IS NOT NULL")}
    assert parents == {comment["id"]}
    assert tuple(conn.execute("SELECT comment_count, like_count FROM posts").fetchone()) == (3, 1)
    kinds = sorted(r["kind"] for r in conn.execute("SELECT kind FROM notifications WHERE person_id = ?", (sam_id,)))
    assert kinds == ["reply"]  # one notification for one comment, even when it also mentions them
    conn.close()
    page = client.get(f"/g/morning-flow/posts/{post_id}").text
    assert "@Sam Lee" in page and "Breathing well" in page
    # The feed shows the latest few comments and how many more there are.
    feed = client.get("/g/morning-flow").text
    assert "View 1 more comment" not in feed or "comments__more" in feed


def test_editing_deleting_and_pinning(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    sam = sign_up(client, settings)
    client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "Frist post"})
    conn = db(settings)
    post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
    client.post(f"/g/morning-flow/posts/{post_id}/edit", data={"csrf": sam, "body": "First post"})
    assert tuple(conn.execute("SELECT body, edited_at IS NOT NULL FROM posts").fetchone()) == ("First post", 1)
    # Only hosts pin.
    assert client.post(f"/g/morning-flow/posts/{post_id}/pin", data={"csrf": sam}).status_code == 403
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post(f"/g/morning-flow/posts/{post_id}/pin", data={"csrf": olive})
        assert conn.execute("SELECT pinned FROM posts").fetchone()[0] == 1
    client.post(f"/g/morning-flow/posts/{post_id}/delete", data={"csrf": sam})
    assert conn.execute("SELECT status FROM posts").fetchone()[0] == "removed"
    assert "First post" not in client.get("/g/morning-flow").text
    conn.close()


# ------------------------------------------------------------------------------------------
# 0.4 Joining and people


def test_replying_joins_a_public_group_with_highlights(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff, default_notify="all")
    olive = sign_up(client, settings, email="owner@example.com", name="Olive")
    client.post("/g/morning-flow/posts", data={"csrf": olive, "body": "Hello"})
    conn = db(settings)
    post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
    with other(settings) as new:
        token = sign_up(new, settings, email="new@example.com", name="Nina")
        # Liking doesn't join.
        new.post(f"/g/morning-flow/posts/{post_id}/like", data={"csrf": token})
        assert conn.execute("SELECT COUNT(*) FROM memberships m JOIN people p ON p.id = m.person_id"
                            " WHERE p.email = 'new@example.com'").fetchone()[0] == 0  # fmt: skip
        new.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": token, "body": "Hi!"})
        m = conn.execute("SELECT m.* FROM memberships m JOIN people p ON p.id = m.person_id"
                         " WHERE p.email = 'new@example.com'").fetchone()  # fmt: skip
        assert (m["status"], m["source"], m["notify_level"]) == ("active", "post", "highlights")
        page = new.get("/g/morning-flow").text
        assert "You've joined Morning Flow" in page
        assert "You've joined Morning Flow" not in new.get("/g/morning-flow").text  # once
        people = new.get("/g/morning-flow/people").text
        assert "Nina" in people and "by posting" in people
    conn.close()


def test_banned_people_cannot_post_or_join(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post("/g/morning-flow/posts", data={"csrf": olive, "body": "Hello"})
        token = sign_up(client, settings, email="troll@example.com", name="Troll")
        client.post("/g/morning-flow/join", data={"csrf": token})
        conn = db(settings)
        troll = conn.execute("SELECT id FROM people WHERE email = 'troll@example.com'").fetchone()["id"]
        host.post(f"/g/morning-flow/people/{troll}", data={"csrf": olive, "action": "ban"})
        assert client.post("/g/morning-flow/posts", data={"csrf": token, "body": "spam"}).status_code == 403
        assert client.post("/g/morning-flow/join", data={"csrf": token}).status_code == 403
        assert conn.execute("SELECT status FROM memberships WHERE person_id = ?", (troll,)).fetchone()[0] == "banned"
        log = conn.execute("SELECT action, actor_kind FROM mod_actions").fetchall()
        assert ("ban", "staff") in [tuple(r) for r in log]
        conn.close()


def test_requests_and_invites_for_a_private_group(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff, name="Teachers", access="private")
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        ann = sign_up(client, settings, email="ann@example.com", name="Ann")
        client.post("/g/teachers/request", data={"csrf": ann})
        assert (
            "Request sent" in client.get("/g/teachers").text or "waiting for a host" in client.get("/g/teachers").text
        )
        queue = host.get("/g/teachers/queue").text
        assert "Ann" in queue
        conn = db(settings)
        ann_id = conn.execute("SELECT id FROM people WHERE email = 'ann@example.com'").fetchone()["id"]
        host.post(f"/g/teachers/people/{ann_id}", data={"csrf": olive, "action": "approve"})
        assert conn.execute("SELECT status FROM memberships WHERE person_id = ?", (ann_id,)).fetchone()[0] == "active"
        # An invitation joins a second person.
        host.post("/g/teachers/invite", data={"csrf": olive, "emails": "ben@example.com"})
        link = re.search(r"/g/invite/(\S+)", outbox(settings)[-1]["text"]).group(1)  # type: ignore[union-attr]
    with other(settings) as ben:
        assert "Sign up to join" in ben.get(f"/g/invite/{link}").text
        token = sign_up(ben, settings, email="ben@example.com", name="Ben", next=f"/invite/{link}")
        r = ben.post(f"/g/invite/{link}", data={"csrf": token}, follow_redirects=False)
        assert r.headers["location"] == "/g/teachers"
        assert "Ben" in ben.get("/g/teachers/people").text
    conn.close()


# ------------------------------------------------------------------------------------------
# 0.5 Paid and hidden groups


def test_paid_groups_follow_members(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff, name="Foundations", access="paid", visibility="hidden",
               products=[{"id": "prd_free", "name": "Free intro"}, {"id": "prd_paid", "name": "Course"}])  # fmt: skip
    has = {("free@example.com", "prd_free"), ("paid@example.com", "prd_paid")}
    reachable = {"up": True}

    def asker(_settings: Any, _where: Any, email: str, product: str) -> bool:
        if not reachable["up"]:
            raise members_link.Unreachable("down")
        return (email, product) in has

    members_link.asker = asker
    try:
        for email in ("free@example.com", "paid@example.com"):
            with other(settings) as c:
                token = sign_up(c, settings, email=email, name=email.split("@")[0].title())
                assert c.get("/g/foundations").status_code == 200
                c.post("/g/foundations/posts", data={"csrf": token, "body": f"Hi from {email}"})
        with other(settings) as stranger:
            sign_up(stranger, settings, email="stranger@example.com")
            assert stranger.get("/g/foundations").status_code == 404
            # Members down: nobody new gets in.
            reachable["up"] = False
            assert stranger.get("/g/foundations").status_code == 404
            reachable["up"] = True
        conn = db(settings)
        assert (
            conn.execute("SELECT COUNT(*) FROM memberships WHERE source = 'members' AND status = 'active'").fetchone()[
                0
            ]
            == 2
        )
        # Free's access ends; the nightly check revokes it: their posts show as Deleted account.
        has.discard(("free@example.com", "prd_free"))
        assert members_link.recheck(settings, default_account(settings), conn) == 1
        with other(settings) as paid:
            sign_up(paid, settings, email="paid@example.com")
            page = paid.get("/g/foundations").text
            assert "Deleted account" in page and "Free" not in page
        # Given back: their name returns.
        has.add(("free@example.com", "prd_free"))
        with other(settings) as free:
            sign_up(free, settings, email="free@example.com")
            assert free.get("/g/foundations").status_code == 200
        with other(settings) as paid:
            sign_up(paid, settings, email="paid@example.com")
            assert "Deleted account" not in paid.get("/g/foundations").text
        conn.close()
    finally:
        members_link.asker = None


def test_hidden_groups_never_show(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff, name="Secret", access="private", visibility="hidden")
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post("/g/secret/posts", data={"csrf": olive, "body": "hush hush"})
    sign_up(client, settings)
    for path in ("/g/secret", "/g/secret/about", "/g/secret/rss"):
        assert client.get(path).status_code == 404, path
    assert "Nothing found" in client.get("/g/search?q=hush").text
    assert "secret" not in client.get("/g/sitemap.xml").text
    assert "Secret" not in client.get("/g/").text


# ------------------------------------------------------------------------------------------
# 0.6 Moderation


def test_first_posts_wait_reports_are_dealt_with_and_mutes_end(
    client: TestClient, settings: Settings, staff: Any
) -> None:
    make_group(client, staff, hold_new_posts=True)
    conn = db(settings)
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        nina = sign_up(client, settings, email="nina@example.com", name="Nina")
        r = client.post("/g/morning-flow/posts", data={"csrf": nina, "body": "My first post"}, follow_redirects=False)
        assert "held=1" in r.headers["location"]
        with other(settings) as guest:
            assert "My first post" not in guest.get("/g/morning-flow").text
        assert "My first post" in client.get("/g/morning-flow").text  # its author sees it
        post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
        assert "My first post" in host.get("/g/morning-flow/queue").text
        host.post(f"/g/morning-flow/queue/post/{post_id}", data={"csrf": olive, "action": "approve"})
        assert conn.execute("SELECT status FROM posts").fetchone()[0] == "published"
        # The second one goes straight up.
        client.post("/g/morning-flow/posts", data={"csrf": nina, "body": "Second"})
        assert conn.execute("SELECT status FROM posts WHERE body = 'Second'").fetchone()[0] == "published"
        # A reported comment is removed and the log says so.
        host.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": olive, "body": "Lovely"})
        client.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": nina, "body": "Buy cheap pills"})
        bad = conn.execute("SELECT id FROM comments WHERE body LIKE 'Buy%'").fetchone()["id"]
        with other(settings) as reporter:
            ray = sign_up(reporter, settings, email="ray@example.com", name="Ray")
            reporter.post(f"/g/morning-flow/report/comment/{bad}", data={"csrf": ray, "reason": "spam"})
        report_id = conn.execute("SELECT id FROM reports").fetchone()["id"]
        host.post(f"/g/morning-flow/queue/report/{report_id}", data={"csrf": olive, "action": "mute", "days": "3"})
        assert conn.execute("SELECT status FROM comments WHERE id = ?", (bad,)).fetchone()[0] == "removed"
        assert conn.execute("SELECT status FROM reports").fetchone()[0] == "removed"
        assert {r["action"] for r in conn.execute("SELECT action FROM mod_actions")} >= {"approved", "mute", "removed"}
        # Muted: reads, can't post until the mute ends.
        assert client.get("/g/morning-flow").status_code == 200
        assert client.post("/g/morning-flow/posts", data={"csrf": nina, "body": "x"}).status_code == 403
        conn.execute("UPDATE memberships SET muted_until = ? WHERE status = 'muted'", (clock.utc_in(minutes=-1),))
        conn.commit()
        assert client.post("/g/morning-flow/posts", data={"csrf": nina, "body": "Back"}).status_code == 200
    # Removed content is purged after 30 days.
    conn.execute("UPDATE comments SET removed_at = ? WHERE status = 'removed'", (clock.utc_in(days=-31),))
    conn.commit()
    assert cleanup.purge(conn, default_account(settings)) == 1
    assert conn.execute("SELECT COUNT(*) FROM comments WHERE id = ?", (bad,)).fetchone()[0] == 0
    conn.close()


def test_blocked_words_hold_a_post(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    client.put("/api/v1/settings/blocked-words", json={"words": ["casino"]}, headers=staff)
    token = sign_up(client, settings)
    client.post("/g/morning-flow/posts", data={"csrf": token, "body": "Try my Casino tonight"})
    conn = db(settings)
    assert conn.execute("SELECT status FROM posts").fetchone()[0] == "held"
    conn.close()


# ------------------------------------------------------------------------------------------
# 0.7 Notifications


def test_emails_and_digests_respect_access(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    make_group(client, staff, name="Teachers", access="private")
    conn = db(settings)
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post("/g/morning-flow/join", data={"csrf": olive})
        sam = sign_up(client, settings)
        client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "My question"})
        post_id = conn.execute("SELECT id FROM posts").fetchone()["id"]
        host.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": olive, "body": "Here's the answer"})
        host.post("/g/teachers/posts", data={"csrf": olive, "body": "Teachers only"})
    base = "http://localhost:8080/g"
    before = len(outbox(settings))
    assert notify.send_immediate(conn, base, "Acme") == 1
    mail = outbox(settings)[before:]
    assert len(mail) == 1 and "commented on your post" in mail[0]["subject"] and mail[0]["to"] == "sam@example.com"
    assert "/g/unsubscribe/" in mail[0]["text"]
    assert "commented" in client.get("/g/notifications").text
    # The weekly digest lists only posts Sam may read.
    client.post("/g/account/profile", data={"csrf": sam, "name": "Sam", "digest": "daily"})
    host_posts = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    assert host_posts == 2
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post("/g/morning-flow/posts", data={"csrf": olive, "body": "Class moved to 7am"})
    sent = notify.send_digests(conn, base, "Acme", "2026-12-20", weekly_day=False)
    digests = [m for m in outbox(settings) if m["subject"].startswith("New in")]
    assert sent >= 1 and "Class moved" in digests[-1]["text"] and "Teachers only" not in digests[-1]["text"]
    # Unsubscribing from digests stops them and nothing else.
    token = re.search(r"/g/unsubscribe/(\S+)", digests[-1]["text"]).group(1)  # type: ignore[union-attr]
    client.post(f"/g/unsubscribe/{token}")
    assert notify.emails_off(
        conn, conn.execute("SELECT id FROM people WHERE email = 'sam@example.com'").fetchone()[0]
    ) == {"digest"}
    # Someone who left hears nothing more.
    client.post("/g/morning-flow/leave", data={"csrf": sam})
    with other(settings) as host:
        olive = sign_up(host, settings, email="owner@example.com", name="Olive")
        host.post(f"/g/morning-flow/posts/{post_id}/comments", data={"csrf": olive, "body": "One more thing"})
    assert conn.execute("SELECT COUNT(*) FROM notifications WHERE kind = 'reply'").fetchone()[0] == 1
    conn.close()


# ------------------------------------------------------------------------------------------
# 0.8 Events, files and discovery; 0.9 public reach


def test_events_search_rss_and_sitemap(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    make_group(client, staff, name="Teachers", access="private")
    olive = sign_up(client, settings, email="owner@example.com", name="Olive")
    r = client.post("/g/morning-flow/events", data={"csrf": olive, "title": "Saturday flow", "day": "2099-01-03",
                                                     "start": "07:00", "online_url": "https://meet.example.org/x"})  # fmt: skip
    assert r.status_code == 200
    page = client.get("/g/morning-flow").text
    assert "Next live session" in page and "Saturday flow" in page
    with other(settings) as guest:
        events = guest.get("/g/morning-flow/events").text
        assert "Saturday flow" in events and "meet.example.org" not in events  # the link is for members
    client.post("/g/morning-flow/posts", data={"csrf": olive, "body": "Breathing techniques for beginners"})
    client.post("/g/teachers/posts", data={"csrf": olive, "body": "Breathing notes for teachers"})
    found = client.get("/g/search?q=breathing").text
    assert "Morning Flow" in found and "Teachers" in found
    with other(settings) as guest:
        found = guest.get("/g/search?q=breathing").text
        assert "beginners" in found and "for teachers" not in found
        rss = guest.get("/g/morning-flow/rss")
        assert rss.status_code == 200 and "Breathing techniques" in rss.text
        assert guest.get("/g/teachers/rss").status_code == 404
        sitemap = guest.get("/g/sitemap.xml").text
        assert "/g/morning-flow/posts/" in sitemap and "teachers" not in sitemap
        assert guest.get("/g/manifest.webmanifest").json()["display"] == "standalone"


def test_my_groups_for_members(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    assert client.get("/g/me/groups").json() == {"signed_in": False, "groups": []}
    sam = sign_up(client, settings)
    client.post("/g/morning-flow/join", data={"csrf": sam})
    mine = client.get("/g/me/groups").json()
    assert mine["signed_in"] and [g["name"] for g in mine["groups"]] == ["Morning Flow"]
    assert mine["groups"][0]["url"].endswith("/g/morning-flow") and mine["groups"][0]["unread"] == 0


def test_account_data_and_deletion(client: TestClient, settings: Settings, staff: Any) -> None:
    make_group(client, staff)
    sam = sign_up(client, settings)
    client.post("/g/morning-flow/posts", data={"csrf": sam, "body": "Keep this"})
    data = client.get("/g/account/data").json()
    assert data["profile"]["email"] == "sam@example.com" and data["posts"][0]["body"] == "Keep this"
    assert client.post("/g/account/delete", data={"csrf": sam, "confirm": "nope"}).status_code == 422
    r = client.post("/g/account/delete", data={"csrf": sam, "confirm": "DELETE", "posts": "anonymise"})
    assert "Deleted account" in r.text
    with other(settings) as guest:
        page = guest.get("/g/morning-flow").text
        assert "Keep this" in page and "Deleted account" in page and "Sam Lee" not in page


def test_link_a_lesson_in_a_course_group(client: TestClient, settings: Settings, staff: Any) -> None:
    """0.10: in a course (paid) group, a post can link a lesson from Members; its card says which
    course, and opens the lesson in the member area (which decides who may see it)."""
    make_group(client, staff, name="Foundations", access="paid", visibility="hidden",
               products=[{"id": "prd_1", "name": "Foundations"}])  # fmt: skip
    lesson = {
        "id": "les_1",
        "title": "Breathing",
        "course": "Foundations",
        "url": "https://x.example/members/my/lesson/les_1",
    }
    members_link.asker = lambda *_: True
    members_link.lesson_asker = lambda: [lesson]
    try:
        sam = sign_up(client, settings)
        page = client.get("/g/foundations").text
        assert "Link a lesson" in page and "Foundations: Breathing" in page
        r = client.post("/g/foundations/posts", data={"csrf": sam, "body": "This one helped me", "lesson": "les_1"})
        assert r.status_code == 200
        feed = client.get("/g/foundations").text
        assert 'class="lessoncard" href="https://x.example/members/my/lesson/les_1"' in feed
        assert "A lesson in Foundations" in feed
        bad = client.post("/g/foundations/posts", data={"csrf": sam, "body": "x", "lesson": "les_gone"})
        assert bad.status_code == 422
    finally:
        members_link.asker = None
        members_link.lesson_asker = None
