"""Keep the server's own calls off its own network.

Link previews read the page someone linked to, from the server. Without a check, anyone could post
a link to the server itself or the local network (a database admin page, a cloud metadata
address) and read the answer in the preview. Calls may only go to public internet addresses
unless GROUPS_ALLOW_PRIVATE_LINKS=1 (for trying things out on your own machine).
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx


class BlockedAddress(Exception):
    pass


def _allowed() -> bool:
    return os.environ.get("GROUPS_ALLOW_PRIVATE_LINKS", "0") == "1"


def _private(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return not addr.is_global or addr.is_multicast


def check_literal(url: str) -> None:
    """Refuse localhost and private IP addresses written out."""
    if _allowed():
        return
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    if host in ("localhost",) or host.endswith((".localhost", ".local", ".internal")):
        raise BlockedAddress(host)
    try:
        if _private(host):
            raise BlockedAddress(host)
    except ValueError:
        pass  # a name, not an address


def check_resolved(url: str) -> None:
    """Just before calling: every address the name points at must be public. A name that
    won't resolve is left to fail on its own."""
    if _allowed():
        return
    check_literal(url)
    parts = urlsplit(url)
    try:
        infos = socket.getaddrinfo(parts.hostname or "", parts.port or 443, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return
    for info in infos:
        if _private(str(info[4][0])):
            raise BlockedAddress(parts.hostname or "")


class _PinnedBackend(httpcore.SyncBackend):
    """Connects only to the public address it has just checked, so a name can't answer with a
    public address for the check and a private one for the call (DNS rebinding). TLS still
    checks the certificate against the name."""

    def connect_tcp(
        self, host: str, port: int, timeout: float | None = None, local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:  # fmt: skip
        if _allowed():
            return super().connect_tcp(host, port, timeout, local_address, socket_options)
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        addresses = [str(info[4][0]) for info in infos]
        if not addresses or any(_private(a) for a in addresses):
            raise BlockedAddress(host)
        return super().connect_tcp(addresses[0], port, timeout, local_address, socket_options)


def guarded_transport() -> httpx.HTTPTransport:
    """An httpx transport that only reaches public internet addresses, checked as it connects."""
    transport = httpx.HTTPTransport(trust_env=False, retries=0)
    transport._pool._network_backend = _PinnedBackend()
    return transport
