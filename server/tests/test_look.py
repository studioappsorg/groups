"""1.1: each person's own look for Groups (Account > How it looks), the same as in Members."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from studioapps.groups.config import Settings
from studioapps.groups.portal import looks

from .conftest import account_db, sign_up


def saved(settings: Settings) -> str:
    conn = account_db(settings)
    try:
        return str(conn.execute("SELECT look FROM people WHERE email = 'sam@example.com'").fetchone()["look"])
    finally:
        conn.close()


def test_the_account_page_offers_the_look(client: TestClient, settings: Settings, group: Any) -> None:
    group()
    sign_up(client, settings)
    page = client.get("/g/account").text
    assert "How it looks" in page and 'name="mode" value="system" checked' in page
    assert 'data-look=""' in page and 'data-look-url="/g/account/look"' in page
    assert client.get("/g/static/look.js").status_code == 200
    # Signed out, nothing of anyone's look is on the page, but the script still is.
    client.cookies.clear()
    page = client.get("/g/").text
    assert "data-look=" not in page and "/static/look.js" in page


def test_a_look_from_the_page_script(client: TestClient, settings: Settings, group: Any) -> None:
    group()
    csrf = sign_up(client, settings)
    r = client.post(
        "/g/account/look",
        data={"look": "dark.white.black.8e44ad.sz2k1c", "csrf": csrf},
        headers={"X-Requested-With": "fetch"},
    )
    assert r.status_code == 204 and saved(settings) == "dark.white.black.8e44ad.sz2k1c"
    page = client.get("/g/account").text
    assert 'data-look="dark.white.black.8e44ad.sz2k1c"' in page and 'aria-label="Purple" checked' in page


def test_a_look_from_the_plain_form(client: TestClient, settings: Settings, group: Any) -> None:
    group()
    csrf = sign_up(client, settings)
    body = {"mode": "system", "light": "white", "dark": "navy", "accent": "app", "csrf": csrf}
    r = client.post("/g/account/look", data=body, follow_redirects=False)
    assert r.status_code == 303 and "member_look=system.white.navy.app." in r.headers["set-cookie"]
    assert looks.chosen(saved(settings))["light"] == "white"


def test_only_the_choices_on_offer(client: TestClient, settings: Settings, group: Any) -> None:
    group()
    csrf = sign_up(client, settings)
    for bad in ("dark.white.charcoal.red.1", "dark.navy.linen.app.1", "light.linen.navy.app"):
        r = client.post("/g/account/look", data={"look": bad, "csrf": csrf}, headers={"X-Requested-With": "fetch"})
        assert r.status_code == 422, bad
    assert saved(settings) == ""
