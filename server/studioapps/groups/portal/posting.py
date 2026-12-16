"""Writing in a group: posts, comments, likes, editing, pinning and reporting (design §6.1, §7.1, §8).

Posting or replying in a public group someone hasn't joined joins them, when the group is open,
they're signed in, have confirmed their age, aren't banned and the group lets members post
(design §7.1). Reacting doesn't join anyone.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.datastructures import UploadFile

from .. import access, audit, community, events, mailout, media, membership, notify, posts, support
from ..db import now, transaction
from ..errors import ProblemError
from ..ids import new_id
from . import C, Csrf, Ctx, routes, throttled, visitor_ip
from .pages import open_group

POSTS_PER_HOUR = 10
COMMENTS_PER_HOUR = 60
REASONS = {
    "spam": "Spam or advertising",
    "abuse": "Harassment or hate",
    "unsafe": "Dangerous or harmful",
    "private": "Someone's private information",
    "other": "Something else",
}


def _refuse(ctx: Ctx, group: sqlite3.Row, reason: str, back: str) -> Response:
    """Send them where they can fix it (sign up, confirm their age), or say why not."""
    code = access.code(reason)
    if code == "sign-up":
        return RedirectResponse(ctx.sign_up_url(back), 303)
    if code == "confirm":
        from .signin import confirm_url

        return RedirectResponse(confirm_url(ctx, back, bool(group["adult_only"])), 303)
    raise ProblemError(403, code or "not-allowed", access.words(reason) or "You can't do that here")


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _auto_join(ctx: Ctx, group: sqlite3.Row, person: sqlite3.Row) -> sqlite3.Row | None:
    """Writing in a public group joins them (design §7.1). Call inside a transaction."""
    gid = group["id"]
    if ctx.viewer.is_member(gid) or ctx.viewer.is_host(gid):
        return ctx.viewer.membership(gid)
    if group["access"] == "public" and group["join_mode"] == "open":
        return membership.join(ctx.conn, group, person["id"], "post")
    return None


async def _uploads(form: Any, name: str) -> list[media.Upload]:
    found = []
    for item in form.getlist(name):
        if isinstance(item, UploadFile) and item.filename:
            data = await item.read(media.MAX_FILE + 1)
            if data:
                found.append(media.Upload(item.filename, item.content_type or "", data))
    return found


@routes.post("/{slug}/posts")
async def new_post(ctx: C, request: Request, slug: str) -> Response:
    form = await request.form(max_files=posts.MAX_PICTURES + 1, max_fields=50)
    group = open_group(ctx, slug)
    back = f"/{slug}"
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(back), 303)
    person = ctx.change(str(form.get("csrf", "")))
    reason = access.why(ctx.viewer, "post", group)
    if reason:
        return _refuse(ctx, group, reason, back)
    if throttled(ctx.conn, f"post:{person['id']}", POSTS_PER_HOUR, 60) or throttled(
        ctx.conn, f"post-ip:{visitor_ip(request)}", POSTS_PER_HOUR * 3, 60
    ):
        raise ProblemError(429, "slow-down", "That's a lot of posts", "Wait a while before posting again.")
    pictures = await _uploads(form, "photos")
    files = await _uploads(form, "file")
    lesson = None
    wanted = str(form.get("lesson", ""))[:100]
    if wanted:
        from .. import members_link

        found = next((x for x in members_link.lessons(ctx.settings, ctx.where) if x["id"] == wanted), None)
        if found is None:
            raise ProblemError(422, "no-lesson", "That lesson isn't there any more", "Choose another one.")
        lesson = {"title": found["title"], "course": found["course"], "url": found["url"]}
    draft = posts.Draft(
        body=str(form.get("body", ""))[: posts.MAX_BODY + 1],
        video_url=str(form.get("video", ""))[:500],
        pictures=pictures,
        file=files[0] if files else None,
        lesson=lesson,
    )
    host = ctx.viewer.is_host(group["id"])
    with transaction(ctx.conn):
        member = _auto_join(ctx, group, person)
        post = posts.create_post(ctx.conn, ctx.where, group, person, member, host, draft)
        if post["status"] == "published":
            if not host:
                posts.counted_published(ctx.conn, group["id"], person["id"])
            notify.after_post(ctx.conn, group, post, membership.shown_name(person, member))
    if post["status"] == "held":
        return ctx.go(f"/{slug}?held=1#post-{post['id']}")
    return ctx.go(f"/{slug}#post-{post['id']}")


def _post(ctx: Ctx, group: sqlite3.Row, post_id: str) -> sqlite3.Row:
    """A post in this group the viewer can see."""
    row = ctx.conn.execute("SELECT * FROM posts WHERE id = ? AND group_id = ?", (post_id, group["id"])).fetchone()
    me = ctx.person["id"] if ctx.person is not None else ""
    if row is None or not access.can(ctx.viewer, "read", group):
        raise ProblemError(404, "not-found", "That post has gone")
    if row["status"] == "removed" or (
        row["status"] == "held" and row["author_id"] != me and not ctx.viewer.is_moderator(group["id"])
    ):
        raise ProblemError(404, "not-found", "That post has gone")
    found: sqlite3.Row = row
    return found


@routes.post("/{slug}/posts/{post_id}/comments")
def new_comment(
    ctx: C, request: Request, slug: str, post_id: str, csrf: Csrf,
    body: Annotated[str, Form(max_length=posts.MAX_COMMENT + 100)], parent: Annotated[str, Form()] = "",
) -> Response:  # fmt: skip
    group = open_group(ctx, slug)
    post = _post(ctx, group, post_id)
    back = f"/{slug}/posts/{post_id}"
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(back), 303)
    person = ctx.change(csrf)
    reason = access.why(ctx.viewer, "comment", group)
    if reason:
        return _refuse(ctx, group, reason, back)
    if post["status"] != "published":
        raise ProblemError(409, "held", "That post is waiting for a host", "Comments open once it's approved.")
    if throttled(ctx.conn, f"comment:{person['id']}", COMMENTS_PER_HOUR, 60):
        raise ProblemError(429, "slow-down", "That's a lot of comments", "Wait a while before commenting again.")
    host = ctx.viewer.is_host(group["id"])
    with transaction(ctx.conn):
        member = _auto_join(ctx, group, person)
        comment = posts.create_comment(ctx.conn, post, group, person, member, host, body, parent, ctx.where)
        if comment["status"] == "published":
            if not host:
                posts.counted_published(ctx.conn, group["id"], person["id"])
            notify.after_comment(ctx.conn, group, post, comment, membership.shown_name(person, member))
    held = "?held=1" if comment["status"] == "held" else ""
    return ctx.go(f"{back}{held}#{comment['id']}")


@routes.post("/{slug}/{kind}/{target_id}/like")
def like(ctx: C, request: Request, slug: str, kind: str, target_id: str, csrf: Csrf) -> Response:
    if kind not in ("posts", "comments"):
        raise ProblemError(404, "not-found", "Not found")
    group = open_group(ctx, slug)
    if ctx.person is None:
        return RedirectResponse(ctx.sign_up_url(f"/{slug}"), 303)
    person = ctx.change(csrf)
    reason = access.why(ctx.viewer, "react", group)
    if reason:
        return _refuse(ctx, group, reason, f"/{slug}")
    target = kind[:-1]
    if target == "post":
        post = _post(ctx, group, target_id)
    else:
        c = ctx.conn.execute("SELECT * FROM comments WHERE id = ? AND status = 'published'", (target_id,)).fetchone()
        if c is None:
            raise ProblemError(404, "not-found", "That comment has gone")
        post = _post(ctx, group, c["post_id"])
    with transaction(ctx.conn):
        liked, count = posts.like(ctx.conn, target, target_id, person["id"])
    if _wants_json(request):
        return JSONResponse({"liked": liked, "likes": count})
    anchor = f"post-{target_id}" if target == "post" else target_id
    return ctx.go(f"/{slug}/posts/{post['id']}#{anchor}" if target == "comment" else f"/{slug}#{anchor}")


def _may_still_write(ctx: Ctx, group: sqlite3.Row) -> None:
    """Editing is writing: someone muted, banned or no longer let in can't change what they wrote."""
    if ctx.viewer.banned(group["id"]) or ctx.viewer.muted(group["id"]) or not access.can(ctx.viewer, "read", group):
        raise ProblemError(403, "cant-edit", "You can't edit here now")


@routes.post("/{slug}/posts/{post_id}/edit")
def edit_post(
    ctx: C, slug: str, post_id: str, csrf: Csrf, body: Annotated[str, Form(max_length=posts.MAX_BODY + 100)]
) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    post = _post(ctx, group, post_id)
    if post["author_id"] != person["id"]:
        raise ProblemError(403, "not-yours", "Only its author can edit a post")
    _may_still_write(ctx, group)
    with transaction(ctx.conn):
        posts.edit_post(ctx.conn, post, body)
    return ctx.go(f"/{slug}/posts/{post_id}")


@routes.post("/{slug}/posts/{post_id}/delete")
def delete_post(ctx: C, slug: str, post_id: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    post = _post(ctx, group, post_id)
    mine = post["author_id"] == person["id"]
    if not (mine or ctx.viewer.is_moderator(group["id"])):
        raise ProblemError(403, "not-yours", "Only its author or a host can delete a post")
    with transaction(ctx.conn):
        posts.remove(ctx.conn, "post", post, person["id"])
        if not mine:
            log_action(ctx, group, "removed", "post", post_id, "")
    return ctx.go(f"/{slug}")


@routes.post("/{slug}/posts/{post_id}/pin")
def pin_post(ctx: C, slug: str, post_id: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    ctx.change(csrf)
    if not ctx.viewer.is_host(group["id"]):
        raise ProblemError(403, "hosts", "Only hosts can pin posts")
    post = _post(ctx, group, post_id)
    with transaction(ctx.conn):
        ctx.conn.execute("UPDATE posts SET pinned = 1 - pinned WHERE id = ?", (post_id,))
        log_action(ctx, group, "unpinned" if post["pinned"] else "pinned", "post", post_id, "")
    return ctx.go(f"/{slug}#post-{post_id}")


def _comment(ctx: Ctx, group: sqlite3.Row, comment_id: str) -> tuple[sqlite3.Row, sqlite3.Row]:
    c = ctx.conn.execute("SELECT * FROM comments WHERE id = ? AND status != 'removed'", (comment_id,)).fetchone()
    if c is None:
        raise ProblemError(404, "not-found", "That comment has gone")
    return c, _post(ctx, group, c["post_id"])


@routes.post("/{slug}/comments/{comment_id}/edit")
def edit_comment(
    ctx: C, slug: str, comment_id: str, csrf: Csrf, body: Annotated[str, Form(max_length=posts.MAX_COMMENT + 100)]
) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    c, post = _comment(ctx, group, comment_id)
    if c["author_id"] != person["id"]:
        raise ProblemError(403, "not-yours", "Only its author can edit a comment")
    _may_still_write(ctx, group)
    with transaction(ctx.conn):
        posts.edit_comment(ctx.conn, c, group["id"], body)
    return ctx.go(f"/{slug}/posts/{post['id']}#{comment_id}")


@routes.post("/{slug}/comments/{comment_id}/delete")
def delete_comment(ctx: C, slug: str, comment_id: str, csrf: Csrf) -> Response:
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    c, post = _comment(ctx, group, comment_id)
    mine = c["author_id"] == person["id"]
    if not (mine or ctx.viewer.is_moderator(group["id"])):
        raise ProblemError(403, "not-yours", "Only its author or a host can delete a comment")
    with transaction(ctx.conn):
        posts.remove(ctx.conn, "comment", c, person["id"])
        if not mine:
            log_action(ctx, group, "removed", "comment", comment_id, "")
    return ctx.go(f"/{slug}/posts/{post['id']}")


# ------------------------------------------------------------------------------------------
# Reporting (design §8)


@routes.get("/{slug}/report/{kind}/{target_id}")
def report_page(ctx: C, slug: str, kind: str, target_id: str) -> Response:
    group = open_group(ctx, slug)
    if ctx.person is None:
        return RedirectResponse(ctx.sign_in_url(f"/{slug}/report/{kind}/{quote(target_id)}"), 303)
    if kind not in ("post", "comment"):
        raise ProblemError(404, "not-found", "Not found")
    if kind == "post":
        _post(ctx, group, target_id)
    else:
        _comment(ctx, group, target_id)
    return ctx.page("report.html", group=group, kind=kind, target_id=target_id, reasons=REASONS,
                    hosted=bool(support.support_email()))  # fmt: skip


@routes.post("/{slug}/report/{kind}/{target_id}")
def report(
    ctx: C, slug: str, kind: str, target_id: str, csrf: Csrf, reason: Annotated[str, Form()],
    note: Annotated[str, Form(max_length=1000)] = "", escalate: Annotated[str, Form()] = "",
) -> Response:  # fmt: skip
    group = open_group(ctx, slug)
    person = ctx.change(csrf)
    why = access.why(ctx.viewer, "report", group)
    if why:
        return _refuse(ctx, group, why, f"/{slug}")
    if reason not in REASONS or kind not in ("post", "comment"):
        raise ProblemError(422, "bad-reason", "Choose a reason")
    if kind == "post":
        post = _post(ctx, group, target_id)
    else:
        _c, post = _comment(ctx, group, target_id)
    if throttled(ctx.conn, f"report:{person['id']}", 20, 60):
        raise ProblemError(429, "slow-down", "That's a lot of reports", "Wait a while, or contact the business.")
    with transaction(ctx.conn):
        already = ctx.conn.execute(
            "SELECT 1 FROM reports WHERE target_type = ? AND target_id = ? AND reporter_id = ? AND status = 'open'",
            (kind, target_id, person["id"]),
        ).fetchone()
        if not already:
            report_id = new_id("report")
            ctx.conn.execute(
                "INSERT INTO reports (id, group_id, target_type, target_id, reporter_id, reason, note, escalated,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (report_id, group["id"], kind, target_id, person["id"], reason, note.strip(),
                 int(escalate == "yes"), now()),
            )  # fmt: skip
            link = f"/{slug}/posts/{post['id']}"
            notify.to_hosts(ctx.conn, group, "report", {"post_id": post["id"], "group": group["name"],
                                                        "slug": group["slug"], "reason": REASONS[reason]})  # fmt: skip
            events.emit(
                ctx.conn, "post.reported",
                {"person": events.person_ref(ctx.conn, person["id"]), "group": events.group_ref(ctx.conn, group["id"]),
                 "report": {"id": report_id, "target": kind, "reason": reason, "link": ctx.url + link,
                            "escalated": escalate == "yes"}},
                f"/groups/{group['id']}/queue",
            )  # fmt: skip
            if escalate == "yes" and support.support_email():
                mailout.queue(
                    ctx.conn, support.support_email(), f"Reported to Studio Apps: {ctx.business}, {group['name']}",
                    f"Someone in {ctx.business}'s community reported a {kind} as {REASONS[reason].lower()} and asked"
                    f" Studio Apps to look.\n\n{note.strip() or '(No note.)'}\n\nIt's in the account's Groups,"
                    f" under Reports (Told Studio Apps). Its address: {ctx.url}{link}\n",
                )  # fmt: skip
    return ctx.page(
        "message.html", title="Thanks for telling us",
        text="The group's hosts will look at it. You won't be named to the person you reported.",
        back=f"/{slug}/posts/{post['id']}",
    )  # fmt: skip


def log_action(ctx: Ctx, group: sqlite3.Row, action: str, target_type: str, target_id: str, detail: str) -> None:
    """The moderation audit log (design §8). Call inside a transaction."""
    person = ctx.person
    kind = "staff" if ctx.viewer.staff else "host"
    ctx.conn.execute(
        "INSERT INTO mod_actions (id, group_id, actor_id, actor_name, actor_kind, action, target_type, target_id,"
        " detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("mod_action"), group["id"], person["id"] if person else "", membership.shown_name(person, None),
         kind, action, target_type, target_id, detail[:500], now()),
    )  # fmt: skip


_ = (audit, community)
