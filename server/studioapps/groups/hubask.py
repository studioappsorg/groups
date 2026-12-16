"""Asking another app straight away, through StudioHub (`POST /_hub/api/apps/groups/accounts/
{account}/ask/{app}/{question}`). Only behind the hub: on an install of its own there's no hub."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from . import tenancy
from .config import Place, Settings


class AskError(Exception):
    """`status` 0: not behind the hub; 404/409/422: the other app said no; 502/503: no answer."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status


def ask(settings: Settings, where: Place, app: str, question: str, body: dict[str, Any]) -> dict[str, Any]:
    if not (settings.hub and settings.hub_url and settings.app_credential):
        raise AskError(0, "Not behind StudioHub")
    account = tenancy.hub_name(settings, where.account_id)
    request = urllib.request.Request(
        f"{settings.hub_url}/_hub/api/apps/groups/accounts/{account}/ask/{app}/{question}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.app_credential}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # the hub's internal address
            reply = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raise AskError(exc.code, f"{app} said {exc.code}") from exc
    except (OSError, ValueError) as exc:
        raise AskError(503, str(exc)[:200]) from exc
    return reply if isinstance(reply, dict) else {}
