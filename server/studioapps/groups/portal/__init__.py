"""The community: what customers and visitors see, at /g/.

Pages are made on the server (Jinja, escaped by default) with clean addresses, so public groups
are quick on a phone and readable by search engines (design §7). A little JavaScript makes liking,
"See more" and video players nicer, and nothing depends on it.

Every page opens with a `Ctx`: the business, its database, and the customer signed in, if anyone
is. Customers sign in with the shared customer sign-in (studioapps.customers): on an install of its
own Groups runs it itself; behind StudioHub (0.11) the hub does, and names the customer in
X-Studio-Customer headers. Staff and customer sessions never cross: a customer whose email is one
of the business's staff hosts every group.

Behind StudioHub the gateway names the business. On its own install, /g/ is the install's first
account, and any others are at /a/<account id>/g/.
"""

from __future__ import annotations

import hmac
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from jinja2 import Environment, PackageLoader
from markdown_it import MarkdownIt
from markupsafe import Markup

from studioapps import customers

from .. import access, clock, membership, tenancy
from ..api.settings import Community, community_settings
from ..config import Place, Settings
from ..db import connect, now, transaction
from ..errors import ProblemError

HERE = Path(__file__).parent
COOKIE = customers.COOKIE

routes = APIRouter(include_in_schema=False)
_markdown = (
    MarkdownIt("commonmark", {"html": False, "linkify": True, "breaks": True})
    .enable("linkify")
    .enable("strikethrough")
    # No ![pictures](from elsewhere): they'd tell another site who reads the group. People
    # upload pictures instead, and links show as links.
    .disable("image")
)


def _link_open(self: Any, tokens: Any, idx: int, options: Any, env: Any) -> str:
    """Links people post are theirs, not the business's: search engines are told so."""
    tokens[idx].attrSet("rel", "nofollow ugc noopener")
    tokens[idx].attrSet("target", "_blank")
    return str(self.renderToken(tokens, idx, options, env))


_markdown.add_render_rule("link_open", _link_open)
env = Environment(
    loader=PackageLoader("studioapps.groups.portal"), autoescape=True, trim_blocks=True, lstrip_blocks=True
)


def render_markdown(text: str) -> Markup:
    """Markdown as HTML. Raw HTML in it is shown as text, and unsafe links are dropped."""
    return Markup(_markdown.render(text or ""))


def community_url(settings: Settings, where: Place) -> str:
    """The community's public address, with no / at the end."""
    if not settings.hub:
        first = tenancy.places(settings)
        if first and first[0].account_id == where.account_id:
            return f"{settings.app_url}g"
    return where.public_base


def path_base(settings: Settings, where: Place) -> str:
    """The community's path on this host, for links the staff's side makes."""
    if not settings.hub:
        first = tenancy.places(settings)
        if not (first and first[0].account_id == where.account_id):
            return f"{settings.prefix}/a/{where.account_id}/g"
    return f"{settings.prefix}/g"


class SignInNeeded(Exception):
    pass


class Ctx:
    def __init__(
        self, request: Request, main: sqlite3.Connection, conn: sqlite3.Connection, where: Place, base: str
    ) -> None:
        self.request, self.main, self.conn, self.where, self.base = request, main, conn, where, base
        self.settings: Settings = request.app.state.settings
        self.business: str = tenancy.get(main, where.account_id)["name"] or "Groups"
        self.look: Community = community_settings(conn)
        self.person: sqlite3.Row | None = None
        self.csrf = ""
        self.hub_customers = False
        """Behind StudioHub the hub signs customers in (its own pages, its own cookie)."""
        self._who()
        self.viewer: access.Viewer = access.viewer_for(conn, self.person, self._staff())

    def _who(self) -> None:
        customer_id, email, name = "", "", ""
        if self.settings.hub and self.request.headers.get("x-studio-customer") is not None:
            self.hub_customers = True
            customer_id = self.request.headers.get("x-studio-customer", "")
            email = self.request.headers.get("x-studio-customer-email", "").lower()
            name = unquote(self.request.headers.get("x-studio-customer-name", ""))
            self.csrf = self.request.headers.get("x-studio-customer-csrf", "")
        else:
            token = self.request.cookies.get(COOKIE, "")
            session = customers.load_session(self.conn, token, "") if token else None
            if session is not None:
                customer_id, email, name = session.customer.id, session.customer.email, session.customer.name
                self.csrf = session.csrf_token
        if not customer_id or not email:
            return
        with transaction(self.conn):
            self.person = membership.ensure_person(self.conn, customer_id, email, name)
            from .joining import apply_waiting_invites

            apply_waiting_invites(self.conn, self.person)

    def _staff(self) -> bool:
        if self.person is None:
            return False
        row = self.main.execute(
            "SELECT 1 FROM users u JOIN account_people m ON m.user_id = u.id"
            " WHERE m.account_id = ? AND u.email = ? AND u.active = 1",
            (self.where.account_id, self.person["email"]),
        ).fetchone()
        return row is not None

    @property
    def url(self) -> str:
        return community_url(self.settings, self.where)

    @property
    def zone(self) -> ZoneInfo:
        if self.person is not None and self.person["timezone"]:
            try:
                return ZoneInfo(self.person["timezone"])
            except (KeyError, ValueError):
                pass
        return clock.zone(self.conn)

    def need(self) -> sqlite3.Row:
        if self.person is None:
            raise SignInNeeded
        return self.person

    def change(self, csrf: str) -> sqlite3.Row:
        """For anything that changes something: signed in, and from our own page."""
        person = self.need()
        if not (csrf and hmac.compare_digest(csrf.encode(), self.csrf.encode())):
            raise ProblemError(403, "csrf", "That page was out of date", "Go back, reload it and try again.")
        return person

    def reload_viewer(self) -> None:
        if self.person is not None:
            self.person = membership.person(self.conn, self.person["id"])
        self.viewer = access.viewer_for(self.conn, self.person, self._staff())

    # What pages show

    def day(self, value: str | None) -> str:
        if not value:
            return ""
        d = datetime.fromisoformat(value).astimezone(self.zone)
        return f"{d.day} {d:%b %Y}"

    def when(self, value: str) -> str:
        d = datetime.fromisoformat(value).astimezone(self.zone)
        hour = d.strftime("%I:%M %p").lstrip("0").lower()
        return f"{d:%a} {d.day} {d:%b}, {hour}"

    def ago(self, value: str) -> str:
        """ "3m", "2h", "Yesterday", "5 Dec": how long ago, the way feeds say it."""
        moment = datetime.fromisoformat(value)
        seconds = (clock.utcnow() - moment).total_seconds()
        if seconds < 60:
            return "Just now"
        if seconds < 3600:
            return f"{int(seconds // 60)}m"
        if seconds < 86400:
            return f"{int(seconds // 3600)}h"
        if seconds < 2 * 86400:
            return "Yesterday"
        d = moment.astimezone(self.zone)
        return f"{d.day} {d:%b}" + ("" if d.year == clock.utcnow().year else f" {d.year}")

    def page(self, template: str, status: int = 200, **data: Any) -> HTMLResponse:
        body = env.get_template(template).render(
            ctx=self, base=self.base, look=self.look, business=self.business, person=self.person, csrf=self.csrf,
            markdown=render_markdown, **data,
        )  # fmt: skip
        return HTMLResponse(body, status, headers=HEADERS)

    def go(self, path: str) -> RedirectResponse:
        return RedirectResponse(self.base + path, 303)

    @property
    def unread(self) -> int:
        """The bell's count."""
        if self.person is None:
            return 0
        from .. import notify

        return notify.unread(self.conn, self.person["id"])

    @property
    def initial(self) -> str:
        if self.person is None:
            return ""
        return ((self.person["name"] or self.person["email"] or "?").strip()[:1] or "?").upper()

    @property
    def here(self) -> str:
        """This page's path and query, for coming back after signing in."""
        path = self.request.url.path
        rest = path[len(self.request.state.inside) :] if path.startswith(self.request.state.inside) else "/"
        query = f"?{self.request.url.query}" if self.request.url.query else ""
        return (rest or "/") + query

    def sign_in_url(self, back: str = "") -> str:
        back = back or self.here
        if self.hub_customers or self.settings.hub:
            return "/_hub/customer/sign-in?next=" + quote(self.base + back, safe="/")
        return f"{self.base}/signin?next={quote(back, safe='/')}"

    def sign_up_url(self, back: str = "") -> str:
        back = back or self.here
        if self.settings.hub:
            return self.sign_in_url(back)
        return f"{self.base}/signup?next={quote(back, safe='/')}"


HEADERS = {
    "Cache-Control": "no-store",
    # Video players check which site they're on, so they're told (the site, never the page).
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; script-src 'self';"
        " frame-src https://player.vimeo.com https://www.youtube-nocookie.com;"
        " object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'"
    ),
}


def _which(request: Request, main: sqlite3.Connection, settings: Settings) -> tuple[Place, str]:
    """Whose community, and the path links start with."""
    named = request.path_params.get("account_id")
    if settings.hub:
        from ..hub import current_account_id

        account_id = current_account_id()
        if named or account_id is None:
            raise ProblemError(404, "not-found", "Page not found")
        base = f"{settings.prefix}/g"
    elif named:
        account_id, base = tenancy.account_id_from(named), f"{settings.prefix}/a/{named}/g"
    else:
        first = tenancy.places(settings)
        if not first:
            raise ProblemError(404, "not-found", "Nothing here yet", "This site is still being set up.")
        account_id, base = first[0].account_id, f"{settings.prefix}/g"
    tenancy.check_open(main, account_id)
    return tenancy.place(settings, account_id), base


def open_ctx(request: Request) -> Iterator[Ctx]:
    settings: Settings = request.app.state.settings
    request.state.portal = settings.prefix + "/g"
    request.state.inside = request.state.portal
    main = connect(settings.database_path)
    try:
        where, base = _which(request, main, settings)
        request.state.portal = request.state.inside = base
        conn = connect(where.database_path)
        try:
            yield Ctx(request, main, conn, where, base)
        finally:
            conn.close()
    finally:
        main.close()


C = Annotated[Ctx, Depends(open_ctx)]
Csrf = Annotated[str, Form()]


def error_page(request: Request, status: int, title: str, detail: str) -> Response:
    html = env.get_template("error.html").render(
        title=title, detail=detail, base=request.state.portal, look=None, business="", person=None, ctx=None
    )
    return HTMLResponse(html, status, headers=HEADERS)


def install(app: FastAPI, prefix: str) -> None:
    from . import account, events, joining, moderation, pages, posting, reach, signin  # noqa: F401  (they add pages)

    # Fixed addresses (/signin, /sitemap.xml) before a group's own (/{slug}…), which would otherwise
    # answer for them, whatever order the modules happen to be imported in.
    routes.routes.sort(key=lambda r: str(getattr(r, "path", "")).startswith("/{"))
    app.include_router(routes, prefix=f"{prefix}/g")
    app.include_router(routes, prefix=f"{prefix}/a/{{account_id}}/g")

    @app.exception_handler(SignInNeeded)
    async def _sign_in(request: Request, exc: SignInNeeded) -> Response:
        base, inside = request.state.portal, request.state.inside
        settings: Settings = request.app.state.settings
        back = request.url.path.removeprefix(inside) if request.method == "GET" else ""
        if request.method != "GET":
            back = request.headers.get("referer", "").partition(inside)[2] or "/"
        if settings.hub:
            return RedirectResponse("/_hub/customer/sign-in?next=" + quote(base + (back or "/"), safe="/"), 303)
        return RedirectResponse(f"{base}/signin" + (f"?next={quote(back, safe='/')}" if back else ""), 303)


def visitor_ip(request: Request) -> str:
    settings: Settings = request.app.state.settings
    peer = request.client.host if request.client else ""
    if settings.hub and peer in settings.gateway_ips:
        forwarded = request.headers.get("x-forwarded-for", "")
        return forwarded.rsplit(",", 1)[-1].strip() or peer
    return peer


def throttled(conn: sqlite3.Connection, key: str, limit: int, minutes: int) -> bool:
    """Count one, and say whether there have been too many. Commits by itself."""
    with transaction(conn):
        conn.execute("DELETE FROM throttle WHERE at < ?", (clock.utc_in(days=-1),))
        since = clock.utc_in(minutes=-minutes)
        n = conn.execute("SELECT COUNT(*) FROM throttle WHERE key = ? AND at > ?", (key, since)).fetchone()[0]
        if n >= limit:
            return True
        conn.execute("INSERT INTO throttle (key, at) VALUES (?, ?)", (key, now()))
        return False


@routes.get("/static/{name}")
def static(name: str) -> Response:
    if name not in ("portal.css", "portal.js", "look.js"):
        raise ProblemError(404, "not-found", "Not found")
    return FileResponse(HERE / "static" / name, headers={"Cache-Control": "public, max-age=600"})
