"""/api/v1/reports: what people have reported, for the business's staff and, on hosted installs,
Studio Apps support (support.py). Removing, dismissing and suspending are logged in the group's
moderation log."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import Field

from .. import audit, community, posts, support
from ..db import now, transaction
from ..deps import Db, MainDb, ReadKey, WriteKey
from ..errors import ProblemError, not_found
from ..schemas import Strict
from .groups import base_of

router = APIRouter(tags=["Reports"])


@router.get("/reports", summary="Reports: open ones first, or only those told to Studio Apps")
def list_reports(
    request: Request, conn: Db, _: ReadKey, status: Literal["open", "all"] = "open", escalated: bool = False
) -> dict[str, Any]:
    where = ["1 = 1"]
    if status == "open":
        where.append("status = 'open'")
    if escalated:
        where.append("escalated = 1")
    rows = conn.execute(
        f"SELECT * FROM reports WHERE {' AND '.join(where)} ORDER BY status = 'open' DESC, created_at DESC LIMIT 200"
    ).fetchall()
    base = base_of(request)
    return {"data": [support.report_view(conn, r, base) for r in rows]}


class Decision(Strict):
    action: Literal["remove", "dismiss"]
    note: Annotated[str, Field(max_length=500)] = ""


@router.post("/reports/{report_id}", summary="Remove what was reported, or dismiss the report")
def decide(report_id: str, body: Decision, request: Request, conn: Db, main: MainDb, who: WriteKey) -> dict[str, Any]:
    by_support = support.is_support(main, who)
    with transaction(conn):
        r = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if r is None:
            raise not_found("Report", report_id)
        if r["status"] != "open":
            raise ProblemError(409, "decided", "That report has been dealt with")
        if body.action == "remove":
            table = "posts" if r["target_type"] == "post" else "comments"
            target = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (r["target_id"],)).fetchone()
            if target is not None and target["status"] != "removed":
                posts.remove(conn, r["target_type"], target, who.id)
            conn.execute(
                "UPDATE reports SET status = 'removed', resolved_by = ?, resolved_at = ?"
                " WHERE target_type = ? AND target_id = ? AND status = 'open'",
                (who.id, now(), r["target_type"], r["target_id"]),
            )
            support.log(conn, r["group_id"], who, by_support, "removed", r["target_type"], r["target_id"], body.note)
        else:
            conn.execute(
                "UPDATE reports SET status = 'dismissed', resolved_by = ?, resolved_at = ? WHERE id = ?",
                (who.id, now(), report_id),
            )
            support.log(conn, r["group_id"], who, by_support, "dismissed report", r["target_type"], r["target_id"],
                        body.note)  # fmt: skip
        fresh = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    return support.report_view(conn, fresh, base_of(request))


class Suspend(Strict):
    why: Annotated[str, Field(min_length=1, max_length=500)]


@router.post("/groups/{group_id}/suspend", summary="Suspend a group: Not found to everyone but the staff")
def suspend(group_id: str, body: Suspend, request: Request, conn: Db, main: MainDb, who: WriteKey) -> dict[str, Any]:
    by_support = support.is_support(main, who)
    with transaction(conn):
        row = community.get(conn, group_id)
        conn.execute(
            "UPDATE groups SET suspended_at = ?, suspended_why = ?, updated_at = ? WHERE id = ?",
            (now(), ("Studio Apps: " if by_support else "") + body.why, now(), row["id"]),
        )
        support.log(conn, row["id"], who, by_support, "suspended", "group", row["id"], body.why)
        audit.record(conn, who, "group", row["id"], "suspended", {"why": [None, body.why]})
    return community.view(conn, community.get(conn, group_id), base_of(request))


@router.post("/groups/{group_id}/restore", summary="Bring a suspended group back")
def restore(group_id: str, request: Request, conn: Db, main: MainDb, who: WriteKey) -> dict[str, Any]:
    by_support = support.is_support(main, who)
    with transaction(conn):
        row = community.get(conn, group_id)
        if row["suspended_why"].startswith("Studio Apps: ") and not by_support:
            raise ProblemError(
                403, "studioapps", "Studio Apps suspended this group", "Contact Studio Apps support to bring it back."
            )
        conn.execute(
            "UPDATE groups SET suspended_at = NULL, suspended_why = '', updated_at = ? WHERE id = ?", (now(), row["id"])
        )
        support.log(conn, row["id"], who, by_support, "restored", "group", row["id"])
        audit.record(conn, who, "group", row["id"], "restored")
    return community.view(conn, community.get(conn, group_id), base_of(request))
