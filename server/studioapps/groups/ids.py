"""Prefixed, time-sortable identifiers such as `grp_01JD0Q5V8Z3K2M4N6P7R8S9T0V` (studioapps.common.ids)."""

from __future__ import annotations

from typing import Final

from studioapps.common import ids

PREFIXES: Final = {
    "account": "acc",
    "user": "usr",
    "api_key": "key",
    "audit": "aud",
    "event": "evt",
    "service_token": "svc",
    "group": "grp",
    "rule": "rul",
    "post": "pst",
    "comment": "cmt",
    "media": "med",
    "group_event": "gev",
    "report": "rep",
    "mod_action": "mod",
    "notification": "ntf",
    "invite": "inv",
    "word": "wrd",
}


def new_id(kind: str) -> str:
    return ids.new_id(PREFIXES[kind])


def has_prefix(value: str, kind: str) -> bool:
    return ids.has_prefix(value, PREFIXES[kind])
