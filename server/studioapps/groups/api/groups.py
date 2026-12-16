"""/api/v1/groups: the account's groups, for the staff (design §6.9)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, File, Request, Response, UploadFile

from .. import audit, community, media
from ..db import now, transaction
from ..deps import Db, ReadKey, WriteKey, place_of
from ..errors import ProblemError

router = APIRouter(prefix="/groups", tags=["Groups"])


def base_of(request: Request) -> str:
    """The community's address, for links in what the staff app shows."""
    from ..portal import community_url

    return community_url(request.app.state.settings, place_of(request))


@router.get("", summary="The account's groups")
def list_groups(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    rows = conn.execute("SELECT * FROM groups WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE").fetchall()
    base = base_of(request)
    return {"data": [community.view(conn, r, base) for r in rows]}


@router.post("", status_code=201, summary="Make a group")
def create_group(body: community.GroupIn, request: Request, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        limit = community.max_groups()
        if conn.execute("SELECT COUNT(*) FROM groups WHERE deleted_at IS NULL").fetchone()[0] >= limit:
            raise ProblemError(
                409, "too-many-groups", f"Up to {limit} groups", "Delete a group you no longer use to make another."
            )
        row = community.create(conn, body)
        audit.record(conn, who, "group", row["id"], "created", {"name": [None, row["name"]]})
    return community.view(conn, row, base_of(request))


@router.get("/bookings-types", summary="Bookings' class types, for a group's Events (behind StudioHub)")
def bookings_types(request: Request, _: ReadKey, conn: Db) -> dict[str, Any]:
    from .. import bookings_link

    return {"data": bookings_link.class_types(request.app.state.settings, place_of(request))}


@router.get("/{group_id}", summary="One group")
def read_group(group_id: str, request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    return community.view(conn, community.get(conn, group_id), base_of(request))


@router.patch("/{group_id}", summary="Change a group's settings")
def update_group(
    group_id: str, body: community.GroupPatch, request: Request, conn: Db, who: WriteKey
) -> dict[str, Any]:
    with transaction(conn):
        row, changes = community.update(conn, community.get(conn, group_id), body)
        if changes:
            audit.record(conn, who, "group", row["id"], "changed", changes)
    return community.view(conn, row, base_of(request))


@router.delete("/{group_id}", status_code=204, summary="Delete a group")
def delete_group(group_id: str, conn: Db, who: WriteKey) -> Response:
    """Its address stops working at once. Its posts are kept for 30 days in case it was a mistake."""
    with transaction(conn):
        row = community.get(conn, group_id)
        conn.execute("UPDATE groups SET deleted_at = ?, slug = slug || '~' || id WHERE id = ?", (now(), row["id"]))
        audit.record(conn, who, "group", row["id"], "deleted", {"name": [row["name"], None]})
    return Response(status_code=204)


@router.put("/{group_id}/cover", summary="Set the group's cover picture")
async def put_cover(
    group_id: str, request: Request, conn: Db, who: WriteKey, file: Annotated[UploadFile, File()]
) -> dict[str, Any]:
    data = await file.read(media.MAX_PICTURE + 1)
    upload = media.Upload(file.filename or "cover", file.content_type or "", data)
    where = place_of(request)
    with transaction(conn):
        row = community.get(conn, group_id)
        old = media.get(conn, row["cover_asset"]) if row["cover_asset"] else None
        picture = media.save_picture(conn, where, upload, "cover", row["id"], who.id)
        conn.execute(
            "UPDATE groups SET cover_asset = ?, updated_at = ? WHERE id = ?", (picture["id"], now(), row["id"])
        )
        if old is not None:
            media.remove(conn, where, old)
        audit.record(conn, who, "group", row["id"], "cover changed")
    return community.view(conn, community.get(conn, group_id), base_of(request))


@router.delete("/{group_id}/cover", summary="Take the cover picture away")
def delete_cover(group_id: str, request: Request, conn: Db, who: WriteKey) -> dict[str, Any]:
    where = place_of(request)
    with transaction(conn):
        row = community.get(conn, group_id)
        old = media.get(conn, row["cover_asset"]) if row["cover_asset"] else None
        if old is None:
            raise ProblemError(404, "not-found", "This group has no cover picture")
        media.remove(conn, where, old)
        conn.execute("UPDATE groups SET cover_asset = '', updated_at = ? WHERE id = ?", (now(), row["id"]))
        audit.record(conn, who, "group", row["id"], "cover removed")
    return community.view(conn, community.get(conn, group_id), base_of(request))


@router.get("/{group_id}/history", summary="Who changed the group, and when")
def group_history(group_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    row = community.get(conn, group_id)
    return {"data": audit.history(conn, "group", row["id"])}
