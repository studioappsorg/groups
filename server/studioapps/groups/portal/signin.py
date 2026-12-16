"""Signing up and signing in (design §7): a link by email, or a password once they've set one.

Signing up asks for an email, a name, confirmation of being 16 or over, the terms, and (when the
business offers one) an explicit newsletter opt-in, recorded with its time. The emailed link signs
them in and takes them back to the page they were on.

Behind StudioHub the hub signs customers in (0.11); people who haven't confirmed their age and the
terms here are asked once, on `/welcome`, before they first take part.
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import RedirectResponse, Response

from studioapps import customers

from .. import mailout
from ..db import now, transaction
from . import COOKIE, C, Csrf, Ctx, routes, throttled, visitor_ip


def _next(value: str) -> str:
    return customers.safe_next(value) or "/"


def _cookie(ctx: Ctx, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=int(customers.SESSION_LIFETIME.total_seconds()), path=ctx.base or "/",
        httponly=True, samesite="lax", secure=ctx.settings.secure_cookies,
    )  # fmt: skip


def _send_link(ctx: Ctx, email: str, name: str, next_path: str, new: bool) -> None:
    """Call inside a transaction."""
    token = customers.new_link(ctx.conn, "", email, name=name, next_path=next_path)
    link = f"{ctx.url}/link/{token}"
    hello = f"Hello {name}," if name else "Hello,"
    what = f"finish joining {ctx.business}'s community" if new else f"sign in to {ctx.business}'s community"
    mailout.queue(
        ctx.conn, email, f"Your link to {what}"[:120],
        f"{hello}\n\nOpen this link to {what}:\n{link}\n\nIt works once, for 30 minutes. If you didn't ask for it,"
        f" you can ignore this email.\n\n{ctx.business}\n",
    )  # fmt: skip


@routes.get("/signin")
def signin_page(ctx: C, next: str = "/") -> Response:
    if ctx.settings.hub:
        return RedirectResponse(ctx.sign_in_url(_next(next)), 303)
    if ctx.person is not None:
        return ctx.go(_next(next))
    return ctx.page("signin.html", next=_next(next))


@routes.post("/signin")
def signin(
    ctx: C, request: Request, email: Annotated[str, Form(max_length=320)],
    password: Annotated[str, Form(max_length=200)] = "", next: Annotated[str, Form()] = "/",
) -> Response:  # fmt: skip
    goto = _next(next)
    email = email.strip().lower()
    ip = visitor_ip(request)
    if throttled(ctx.conn, f"signin:{ip}", 20, 15) or throttled(ctx.conn, f"signin:{email}", 10, 15):
        return ctx.page("signin.html", 429, next=goto, email=email, error="Too many tries. Wait a few minutes.")
    if password:
        with transaction(ctx.conn):
            found = customers.authenticate(ctx.conn, "", email, password)
            token = customers.start_session(ctx.conn, found.id, request.headers.get("user-agent", "")) if found else ""
        if not token:
            return ctx.page("signin.html", 401, next=goto, email=email, error="That email and password don't match.")
        response = ctx.go(goto)
        _cookie(ctx, response, token)
        return response
    try:
        customers.normalise_email(email)
    except customers.CustomerProblem:
        return ctx.page("signin.html", 422, next=goto, email=email, error="That isn't an email address.")
    with transaction(ctx.conn):
        known = customers.find(ctx.conn, "", email)
        if known is not None:  # Nothing is said either way, so the page doesn't show who has an account.
            _send_link(ctx, email, known.name, goto, new=False)
    return ctx.page("sent.html", email=email, next=goto)


@routes.get("/signup")
def signup_page(ctx: C, next: str = "/") -> Response:
    if ctx.settings.hub:
        return RedirectResponse(ctx.sign_in_url(_next(next)), 303)
    if ctx.person is not None:
        return ctx.go(_next(next))
    return ctx.page("signup.html", next=_next(next), form={})


@routes.post("/signup")
def signup(
    ctx: C, request: Request,
    email: Annotated[str, Form(max_length=320)],
    name: Annotated[str, Form(max_length=80)] = "",
    age: Annotated[str, Form()] = "",
    terms: Annotated[str, Form()] = "",
    newsletter: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/",
) -> Response:  # fmt: skip
    goto = _next(next)
    form = {"email": email, "name": name, "age": age, "terms": terms, "newsletter": newsletter}
    if throttled(ctx.conn, f"signup:{visitor_ip(request)}", 10, 60):
        return ctx.page("signup.html", 429, next=goto, form=form, error="Too many sign-ups from here. Try later.")
    try:
        email = customers.normalise_email(email)
    except customers.CustomerProblem:
        return ctx.page("signup.html", 422, next=goto, form=form, error="That isn't an email address.")
    if age not in ("16", "18"):
        return ctx.page("signup.html", 422, next=goto, form=form, error="Confirm you're 16 or over to join.")
    if terms != "yes":
        return ctx.page("signup.html", 422, next=goto, form=form, error="Accept the terms to join.")
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO signups (email, name, age, newsletter, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (email) DO UPDATE SET name = excluded.name, age = excluded.age,"
            " newsletter = excluded.newsletter, created_at = excluded.created_at",
            (email, name.strip(), age, int(newsletter == "yes" and bool(ctx.look.newsletter)), now()),
        )
        _send_link(ctx, email, name.strip(), goto, new=customers.find(ctx.conn, "", email) is None)
    return ctx.page("sent.html", email=email, next=goto)


@routes.get("/link/{token}")
def link_page(ctx: C, token: str) -> Response:
    """Opening the link doesn't use it (mail scanners open links): pressing Continue does."""
    return ctx.page("link.html", token=token)


@routes.post("/link/{token}")
def use_link(ctx: C, request: Request, token: str, tz: Annotated[str, Form(max_length=60)] = "") -> Response:
    with transaction(ctx.conn):
        try:
            customer, goto = customers.use_link(ctx.conn, "", token)
        except customers.CustomerProblem as exc:
            return ctx.page("message.html", 410, title="That link has been used", text=str(exc), back="/signin")
        from .. import membership

        person = membership.ensure_person(ctx.conn, customer.id, customer.email, customer.name)
        signup_row = ctx.conn.execute("SELECT * FROM signups WHERE email = ?", (customer.email,)).fetchone()
        if signup_row is not None:
            ctx.conn.execute(
                "UPDATE people SET age_confirmed = ?, terms_at = ?, name = CASE WHEN ? != '' THEN ? ELSE name END,"
                " newsletter_at = CASE WHEN ? THEN ? ELSE newsletter_at END WHERE id = ?",
                (signup_row["age"], now(), signup_row["name"], signup_row["name"], signup_row["newsletter"], now(),
                 person["id"]),
            )  # fmt: skip
            ctx.conn.execute("DELETE FROM signups WHERE email = ?", (customer.email,))
        _save_zone(ctx, person["id"], tz)
        session = customers.start_session(ctx.conn, customer.id, request.headers.get("user-agent", ""))
    response = ctx.go(_next(goto))
    _cookie(ctx, response, session)
    return response


def _save_zone(ctx: Ctx, person_id: str, tz: str) -> None:
    from zoneinfo import ZoneInfo

    try:
        ZoneInfo(tz)
    except Exception:
        return
    ctx.conn.execute("UPDATE people SET timezone = ? WHERE id = ? AND timezone != ?", (tz, person_id, tz))


@routes.post("/zone")
def save_zone(ctx: C, csrf: Csrf, tz: Annotated[str, Form(max_length=60)]) -> Response:
    """The browser's time zone, sent once by the page script (design §6.3)."""
    person = ctx.change(csrf)
    with transaction(ctx.conn):
        _save_zone(ctx, person["id"], tz)
    return Response(status_code=204)


@routes.post("/signout")
def signout(ctx: C, csrf: Csrf) -> Response:
    ctx.change(csrf)
    if ctx.settings.hub:
        return RedirectResponse("/_hub/customer/sign-out", 303)
    with transaction(ctx.conn):
        customers.end_session(ctx.conn, ctx.request.cookies.get(COOKIE, ""))
    response = ctx.go("/")
    response.delete_cookie(COOKIE, path=ctx.base or "/")
    return response


@routes.get("/welcome")
def welcome_page(ctx: C, next: str = "/", adult: int = 0) -> Response:
    """Confirming age and the terms, once, for someone who signed in somewhere else (the hub)."""
    ctx.need()
    return ctx.page("welcome.html", next=_next(next), adult=bool(adult))


@routes.post("/welcome")
def welcome(
    ctx: C, csrf: Csrf, age: Annotated[str, Form()] = "", terms: Annotated[str, Form()] = "",
    newsletter: Annotated[str, Form()] = "", next: Annotated[str, Form()] = "/",
) -> Response:  # fmt: skip
    person = ctx.change(csrf)
    goto = _next(next)
    if age not in ("16", "18") or terms != "yes":
        return ctx.page(
            "welcome.html", 422, next=goto, adult=False, error="Confirm your age and accept the terms to take part."
        )
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE people SET age_confirmed = ?, terms_at = ?,"
            " newsletter_at = CASE WHEN ? THEN ? ELSE newsletter_at END WHERE id = ?",
            (age, now(), int(newsletter == "yes" and bool(ctx.look.newsletter)), now(), person["id"]),
        )
    return ctx.go(goto)


def confirm_url(ctx: Ctx, back: str, adult: bool = False) -> str:
    return f"{ctx.base}/welcome?next={quote(back, safe='/')}" + ("&adult=1" if adult else "")
