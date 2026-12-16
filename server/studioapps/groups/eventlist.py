"""What Groups tells other apps about (design §11.6). Kept small until the automations review
across all apps: names are hard to change once people build automations on them."""

from __future__ import annotations

from typing import Any

_PERSON = {"email": "sam@example.com", "name": "Sam Lee", "person_id": "cus_01JEXAMPLE0000000000000000"}
_GROUP = {"id": "grp_01JEXAMPLE0000000000000000", "name": "Morning Flow", "slug": "morning-flow", "access": "public"}
_REPORT = {"id": "rep_01JEXAMPLE0000000000000000", "target": "post", "reason": "spam", "link": ""}

EVENTS: dict[str, tuple[str, bool, dict[str, Any]]] = {
    # name: (in words, shown in the hub's feed, an example)
    "group.joined": ("{person.name} joined {group.name}", True, {"person": _PERSON, "group": _GROUP, "how": "join"}),
    "group.left": ("{person.name} left {group.name}", True, {"person": _PERSON, "group": _GROUP, "how": "left"}),
    "post.reported": ("Something in {group.name} was reported", True, {"person": _PERSON, "group": _GROUP, "report": _REPORT}),
}  # fmt: skip
