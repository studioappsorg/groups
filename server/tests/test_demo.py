"""The Demo module's sample community (demo.py; docs/Demo-format.md)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from studioapps.groups import tenancy
from studioapps.groups.config import Settings
from studioapps.groups.db import connect

from .hubkit import IDS, provision, signed, visitor
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind

DOCUMENT: dict[str, Any] = json.loads((Path(__file__).parent / "demo" / "groups.json").read_text())
DEMO = "/_studio/accounts/acme/demo"


def db(settings: Settings) -> Any:
    return connect(tenancy.place(settings, IDS["acme"]).database_path)


def test_the_sample_community_loads_and_people_keep_it_when_they_sign_in(app: TestClient, behind: Settings) -> None:
    provision(app, "acme")
    assert app.get(DEMO, headers=signed()).json() == {"empty": True, "format": 1}
    r = app.post(f"{DEMO}/load", json=DOCUMENT, headers=signed())
    assert r.status_code == 200, r.text
    result = r.json()
    records = DOCUMENT["records"]
    assert result["counts"] == {
        "groups": 2, "people": len(records["staff"]) + len(records["people"]), "posts": len(records["posts"]),
        "comments": len(records["comments"]), "likes": len(records["likes"]), "events": len(records["events"]),
    }  # fmt: skip
    assert result["warnings"] == []
    assert app.get(DEMO, headers=signed()).json()["empty"] is False
    conn = db(behind)
    circle = conn.execute("SELECT * FROM groups WHERE slug = 'members-circle'").fetchone()
    assert circle["access"] == "paid"
    assert {r[0] for r in conn.execute("SELECT product_id FROM group_products")} == set(DOCUMENT["refs"].values())
    post = conn.execute("SELECT * FROM posts WHERE body LIKE 'Did my first headstand%'").fetchone()
    assert post["comment_count"] == 3 and post["like_count"] >= 1
    assert conn.execute("SELECT as_host FROM posts WHERE pinned = 1 LIMIT 1").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM mail_queue").fetchone()[0] == 0
    lapsed = conn.execute("SELECT * FROM people WHERE deleted_at IS NOT NULL").fetchall()
    assert len(lapsed) == 1 and lapsed[0]["name"] == ""
    news = app.get("/groups/g/studio-news", headers=visitor("acme"))
    assert news.status_code == 200 and "New timetable" in news.text
    # Sarah signs in through the hub for the first time: her post and likes come with her.
    sarah = {**visitor("acme"), "X-Studio-Customer": "cus_SARAH", "X-Studio-Customer-Email": "member@swanriveryoga.example",
             "X-Studio-Customer-Name": "Sarah%20Whitfield", "X-Studio-Customer-Csrf": "tok"}  # fmt: skip
    app.get("/groups/g/", headers=sarah).raise_for_status()
    conn = db(behind)
    assert conn.execute("SELECT author_id FROM posts WHERE body LIKE 'Did my%'").fetchone()[0] == "cus_SARAH"
    assert conn.execute("SELECT COUNT(*) FROM memberships WHERE person_id = 'cus_SARAH'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM comments WHERE author_id = 'cus_SARAH'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM people WHERE email = 'member@swanriveryoga.example'").fetchone()[0] == 1
    assert "Members&#39; Circle" in app.get("/groups/g/", headers=sarah).text
    # A second load is refused; a reset replaces it.
    assert app.post(f"{DEMO}/load", json=DOCUMENT, headers=signed()).status_code == 409
    again = app.post(f"{DEMO}/load", json=DOCUMENT | {"replace": True}, headers=signed())
    assert again.status_code == 200 and again.json()["counts"]["posts"] == len(DOCUMENT["records"]["posts"])
    conn = db(behind)
    assert conn.execute("SELECT COUNT(*) FROM groups").fetchone()[0] == 2
    indexed = len(DOCUMENT["records"]["posts"]) + len(DOCUMENT["records"]["comments"])
    assert conn.execute("SELECT COUNT(*) FROM search").fetchone()[0] == indexed


def test_a_bad_document_is_refused_and_nothing_is_written(app: TestClient, behind: Settings) -> None:
    provision(app, "acme")
    bad = copy.deepcopy(DOCUMENT)
    bad["records"]["posts"][1]["author"] = "nobody"
    bad["records"]["deleted"] = []
    r = app.post(f"{DEMO}/load", json=bad, headers=signed())
    assert r.status_code == 422 and "nobody" in r.text
    assert app.get(DEMO, headers=signed()).json()["empty"] is True
    assert app.post(f"{DEMO}/load", json=DOCUMENT | {"format": 2}, headers=signed()).status_code == 422
    assert app.get(DEMO).status_code in (401, 403)
