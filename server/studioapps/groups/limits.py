"""How big a request the community will read (1.0 hardening).

The community is open to anyone, so a request to it can't be bigger than the largest post: ten
pictures and a file, with room for the form around them. Bigger requests are refused before
they're read, whether or not they say how big they are. Staff routes (a backup being restored,
say) aren't limited here: they need a sign-in first.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import media, posts

MAX_COMMUNITY_REQUEST = posts.MAX_PICTURES * media.MAX_PICTURE + media.MAX_FILE + (5 << 20)


class _TooBig(Exception):
    pass


class CommunityRequestLimit:
    def __init__(self, app: ASGIApp, prefix: str, limit: int = MAX_COMMUNITY_REQUEST) -> None:
        self.app = app
        base = prefix.rstrip("/")
        self.community = (f"{base}/g/", f"{base}/a/")
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] != "http" or not (path.startswith(self.community[0]) or (
            path.startswith(self.community[1]) and "/g/" in path
        )):  # fmt: skip
            await self.app(scope, receive, send)
            return
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.limit:
            await self._refuse(send)
            return
        seen = 0
        started = False

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    raise _TooBig
            return message

        async def watching(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, watching)
        except _TooBig:
            if not started:
                await self._refuse(send)

    async def _refuse(self, send: Send) -> None:
        body: dict[str, Any] = {
            "type": "https://getstudioapps.com/problems/groups/too-big",
            "title": "That's too big to send",
            "status": 413,
            "detail": f"Up to {posts.MAX_PICTURES} pictures of {media.MAX_PICTURE >> 20} MB and one file of"
            f" {media.MAX_FILE >> 20} MB in a post.",
        }
        data = json.dumps(body).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/problem+json"), (b"content-length", str(len(data)).encode())]})  # fmt: skip
        await send({"type": "http.response.body", "body": data})
