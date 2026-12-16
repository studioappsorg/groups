"""/api/v1/settings: the open account's settings (owners change them)."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Request
from pydantic import Field, field_validator

from .. import mailer
from ..config import Settings
from ..db import now, transaction
from ..deps import Db, OwnerKey, OwnerReadKey, ReadKey
from ..schemas import Strict

router = APIRouter(prefix="/settings", tags=["Settings"])


class General(Strict):
    timezone: Annotated[str, Field(max_length=60)] = "Australia/Perth"
    currency: Annotated[str, Field(min_length=3, max_length=3)] = "AUD"
    week_starts: Annotated[int, Field(ge=0, le=6)] = 1
    """0 Sunday … 6 Saturday."""
    date_format: Literal["", "dmy", "mdy", "ymd"] = ""
    """How dates are written: 31/12/2026, 12/31/2026 or 2026-12-31. Empty: as each browser does."""

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError(f"Unknown time zone {value!r}")
        return value

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        return value.upper()


def get_section(conn: sqlite3.Connection, key: str, model: type[Any]) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    data = json.loads(row["value"]) if row else {}
    try:
        return model(**data)
    except ValueError:
        return model()


def put_section(conn: sqlite3.Connection, key: str, value: Strict) -> None:
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, value.model_dump_json(), now()),
    )


def general(conn: sqlite3.Connection) -> General:
    result: General = get_section(conn, "general", General)
    return result


class RoleNamesIn(Strict):
    user: Annotated[str, Field(max_length=30)] = ""
    """What the everyday role is called here, e.g. Staff. Empty: User (or Member, behind StudioHub)."""

    @field_validator("user")
    @classmethod
    def _not_owner(cls, value: str) -> str:
        if value.lower() == "owner":
            raise ValueError("two roles can't have the same name")
        return value


def role_names(conn: sqlite3.Connection) -> RoleNamesIn:
    result: RoleNamesIn = get_section(conn, "roles", RoleNamesIn)
    return result


def _hub(request: Request) -> bool:
    config: Settings = request.app.state.settings
    return config.hub


@router.get("", summary="The account's settings")
def read_settings(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    """`locked` lists the fields StudioHub looks after, with where in the hub to change each."""
    from .. import shared

    hub = _hub(request)
    return {
        "general": general(conn).model_dump(),
        "role_names": {"owner": "Owner", "user": role_names(conn).user or "User"},
        "locked": shared.locked(conn, hub),
    }


@router.put("/general", summary="Change the general settings")
def put_general(body: General, request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from .. import shared

    before = general(conn).model_dump()
    changed = {k for k, v in body.model_dump().items() if before[k] != v}
    shared.refuse_locked(conn, _hub(request), changed)
    with transaction(conn):
        put_section(conn, "general", body)
    return body.model_dump()


@router.put("/roles", summary="Rename the everyday role")
def put_roles(body: RoleNamesIn, request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from .. import shared

    shared.refuse_locked(conn, _hub(request), {"role_names"})
    with transaction(conn):
        put_section(conn, "roles", body)
    return body.model_dump()


@router.get("/timezones", summary="Time zone names")
def timezones(_: ReadKey) -> dict[str, Any]:
    return {"data": sorted(z for z in available_timezones() if "/" in z and not z.startswith("Etc/"))}


# ---------------------------------------------------------------------------
# How the community looks to customers, and its terms


class Community(Strict):
    accent: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#2f6f8f"
    logo_url: Annotated[str, Field(max_length=1000, pattern=r"^(https://\S+)?$")] = ""
    support_email: Annotated[str, Field(max_length=200, pattern=r"^(\S+@\S+)?$")] = ""
    terms_url: Annotated[str, Field(max_length=1000, pattern=r"^(https?://\S+)?$")] = ""
    """The business's own terms. Empty: Groups' plain terms page (/terms)."""
    newsletter: Annotated[str, Field(max_length=200)] = ""
    """The newsletter opt-in's wording at sign-up. Empty: no opt-in is offered."""


def community_settings(conn: sqlite3.Connection) -> Community:
    result: Community = get_section(conn, "community", Community)
    return result


@router.get("/community", summary="How the community looks to customers")
def read_community(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    from ..deps import place_of

    return {**community_settings(conn).model_dump(), "url": place_of(request).public_base + "/"}


@router.put("/community", summary="Change how the community looks")
def put_community(body: Community, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        put_section(conn, "community", body)
    return body.model_dump()


# ---------------------------------------------------------------------------
# Email sending (SMTP)


class SmtpIn(Strict):
    host: Annotated[str, Field(max_length=200)] = ""
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    username: Annotated[str, Field(max_length=200)] = ""
    password: Annotated[str, Field(max_length=500)] | None = None
    """Leave out to keep the current password."""
    security: Literal["starttls", "tls", "none"] = "starttls"
    from_name: Annotated[str, Field(max_length=200)] = ""
    from_email: Annotated[str, Field(max_length=200)] = ""


class TestSend(Strict):
    to: Annotated[str, Field(min_length=3, max_length=200)]


@router.get("/smtp", summary="Email sending settings (no password)")
def read_smtp(request: Request, conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    from .. import shared

    return mailer.smtp_settings(conn).public() | {"hub": shared.sending_view(request.app.state.settings, conn)}


@router.put("/smtp", summary="Change email sending settings")
def put_smtp(body: SmtpIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    current = mailer.smtp_settings(conn)
    data = body.model_dump()
    if body.password is None:
        data["password"] = current.password
    updated = mailer.Smtp(**data)
    with transaction(conn):
        put_section(conn, "smtp", updated)
    return updated.public()


@router.post("/smtp/test", summary="Send a test email")
def test_smtp(body: TestSend, request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    config = mailer.smtp_settings(conn)
    message = mailer.Message(
        to=body.to,
        subject="Groups test email",
        text="This is a test from Groups. Your email settings work.",
    )
    try:
        mailer.send(config, [mailer.build(message, config)])
    except mailer.SendError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"Sent to {body.to}."}


# ---------------------------------------------------------------------------
# Members: who's in paid groups (members_link.py)


class MembersIn(Strict):
    url: Annotated[str, Field(max_length=300, pattern=r"^(https?://\S+)?$")] = ""
    api_key: Annotated[str, Field(max_length=200)] | None = None
    """Leave out to keep the current key."""


def _members_view(request: Request, conn: sqlite3.Connection) -> dict[str, Any]:
    from .. import members_link

    own = members_link.settings_of(conn)
    return {"url": own.url, "key_set": bool(own.api_key), "configured": own.configured, "hub": _hub(request)}


@router.get("/members", summary="The connection to Members, for paid groups")
def read_members(request: Request, conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    return _members_view(request, conn)


@router.put("/members", summary="Change the connection to Members")
def put_members(body: MembersIn, request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from .. import members_link

    current = members_link.settings_of(conn)
    updated = members_link.MembersSettings(
        url=body.url.rstrip("/"), api_key=current.api_key if body.api_key is None else body.api_key
    )
    with transaction(conn):
        put_section(conn, "members", updated)
    return _members_view(request, conn)


@router.post("/members/test", summary="Check Groups can ask Members")
def test_members(request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from .. import members_link
    from ..deps import place_of

    try:
        members_link.has_access(conn, request.app.state.settings, place_of(request), "nobody@example.invalid", "test")
    except members_link.Unreachable as exc:
        return {"ok": False, "message": f"Groups couldn't ask Members: {exc}"}
    return {"ok": True, "message": "Groups can ask Members."}


# ---------------------------------------------------------------------------
# Where pictures and files are kept (storage.py)


class S3In(Strict):
    endpoint: str = ""
    bucket: str = ""
    region: str = "auto"
    access_key: str = ""
    secret_key: str | None = None
    """Leave out to keep the current one."""


def _merged(conn: sqlite3.Connection, body: S3In) -> Any:
    from .. import storage
    from ..errors import ProblemError

    data = body.model_dump()
    if body.secret_key is None:
        data["secret_key"] = storage.own_settings(conn).secret_key
    try:
        return storage.S3Settings(**data)
    except ValueError as exc:
        raise ProblemError(
            422,
            "validation",
            "Those settings aren't right",
            "The endpoint looks like https://….r2.cloudflarestorage.com",
        ) from exc


def _files_view(conn: sqlite3.Connection) -> dict[str, Any]:
    from .. import storage

    s = storage.own_settings(conn)
    return {
        **s.model_dump(exclude={"secret_key"}), "secret_set": bool(s.secret_key), "configured": s.configured,
        "by_server": storage.server_settings().configured and not s.configured,
    }  # fmt: skip


@router.get("/files", summary="Where pictures and files are kept")
def read_files(conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    return _files_view(conn)


@router.put("/files", summary="Change where pictures and files are kept")
def put_files(body: S3In, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        put_section(conn, "s3", _merged(conn, body))
    return _files_view(conn)


@router.post("/files/test", summary="Check the file storage works")
def test_files(body: S3In, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from .. import storage

    s3 = _merged(conn, body)
    if not s3.configured:
        return {"ok": False, "message": "Fill in every box first."}
    problem = storage.test(s3)
    return {"ok": not problem, "message": problem or "It works."}


# ---------------------------------------------------------------------------
# Blocked words (design §8): content with one waits for a host


class WordsIn(Strict):
    words: Annotated[list[Annotated[str, Field(min_length=1, max_length=100)]], Field(max_length=500)] = []


@router.get("/blocked-words", summary="Words and phrases that send a post to the queue, in every group")
def read_words(conn: Db, _: ReadKey) -> dict[str, Any]:
    rows = conn.execute("SELECT phrase FROM blocked_words WHERE group_id IS NULL ORDER BY phrase").fetchall()
    return {"words": [r["phrase"] for r in rows]}


@router.put("/blocked-words", summary="Change the blocked words for every group")
def put_words(body: WordsIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    from ..ids import new_id

    cleaned = sorted({" ".join(w.lower().split()) for w in body.words if w.strip()})
    with transaction(conn):
        conn.execute("DELETE FROM blocked_words WHERE group_id IS NULL")
        for phrase in cleaned:
            conn.execute(
                "INSERT INTO blocked_words (id, group_id, phrase) VALUES (?, NULL, ?)", (new_id("word"), phrase)
            )
    return {"words": cleaned}
