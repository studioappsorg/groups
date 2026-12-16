"""What other apps may ask Groups straight away, through the hub (contract 2 `answers`).

`groups.list`: the account's groups, for Members' course settings picker (design §11.2): id,
name, address and access. Hidden groups are included (Members links them to courses).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .config import Place
from .errors import ProblemError

ANSWERS: list[dict[str, Any]] = [
    {"name": "groups.list", "callers": ["members"], "summary": "The business's groups, for linking one to a course"},
]


def answer(conn: sqlite3.Connection, where: Place, question: str, given: dict[str, Any], asker: str) -> dict[str, Any]:
    if question == "groups.list":
        rows = conn.execute(
            "SELECT id, slug, name, access, visibility FROM groups WHERE deleted_at IS NULL AND suspended_at IS NULL ORDER BY name"
        ).fetchall()
        return {"groups": [{**dict(r), "url": f"{where.public_base}/{r['slug']}"} for r in rows]}
    raise ProblemError(404, "no-question", f"Groups can't answer {question!r}", None)
