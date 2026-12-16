"""Public reach and the phone (design §7, iteration 0.9): an RSS feed per public group, a sitemap of
public groups and posts, and the web app manifest so the community can go on a home screen.

Only public groups and published posts ever appear here: never a private, paid or hidden group,
whoever asks."""

from __future__ import annotations

from datetime import datetime
from email.utils import format_datetime
from html import escape

from fastapi.responses import Response

from .. import community, posts
from ..errors import ProblemError
from . import C, routes

FEED_POSTS = 30


@routes.get("/manifest.webmanifest")
def manifest(ctx: C) -> Response:
    import json

    data = {
        "name": f"{ctx.business} groups",
        "short_name": ctx.business[:12] or "Groups",
        "start_url": f"{ctx.base}/",
        "scope": f"{ctx.base}/",
        "display": "standalone",
        "background_color": "#f3efe7",
        "theme_color": ctx.look.accent,
        "icons": [{"src": f"{ctx.base}/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"}],
    }
    return Response(
        json.dumps(data), media_type="application/manifest+json", headers={"Cache-Control": "public, max-age=3600"}
    )


@routes.get("/icon.svg")
def icon(ctx: C) -> Response:
    letter = escape((ctx.business or "G")[:1].upper())
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        f'<rect width="512" height="512" rx="96" fill="{escape(ctx.look.accent)}"/>'
        '<text x="256" y="340" font-family="system-ui, sans-serif" font-size="260" font-weight="700" fill="#fff"'
        f' text-anchor="middle">{letter}</text></svg>'
    )
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


def _rfc822(value: str) -> str:
    return format_datetime(datetime.fromisoformat(value))


@routes.get("/{slug}/rss")
def rss(ctx: C, slug: str) -> Response:
    group = community.find(ctx.conn, slug)
    if group is None or group["slug"] != slug or group["access"] != "public":
        raise ProblemError(404, "not-found", "Not found")
    rows = ctx.conn.execute(
        "SELECT p.*, pe.name AS author FROM posts p LEFT JOIN people pe ON pe.id = p.author_id"
        " WHERE p.group_id = ? AND p.status = 'published' ORDER BY p.created_at DESC LIMIT ?",
        (group["id"], FEED_POSTS),
    ).fetchall()
    link = f"{ctx.url}/{slug}"
    items = []
    for r in rows:
        text = posts.for_display(r["body"]).replace("**", "")
        url = f"{link}/posts/{r['id']}"
        slugged = posts.slug_of(r["body"])
        if slugged:
            url += f"-{slugged}"
        title = " ".join(text.split())[:80] or "A post"
        items.append(
            f'<item><title>{escape(title)}</title><link>{escape(url)}</link><guid isPermaLink="true">{escape(url)}</guid>'
            f"<pubDate>{_rfc822(r['created_at'])}</pubDate><description>{escape(text[:2000])}</description></item>"
        )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>{escape(group['name'])}</title><link>{escape(link)}</link>"
        f"<description>{escape(group['description'] or group['name'])}</description>{''.join(items)}</channel></rss>"
    )
    return Response(body, media_type="application/rss+xml", headers={"Cache-Control": "public, max-age=600"})


@routes.get("/sitemap.xml")
def sitemap(ctx: C) -> Response:
    urls = [f"{ctx.url}/"]
    for g in ctx.conn.execute(
        "SELECT * FROM groups WHERE deleted_at IS NULL AND suspended_at IS NULL AND access = 'public' AND visibility = 'visible'"
    ).fetchall():
        urls.append(f"{ctx.url}/{g['slug']}")
        for p in ctx.conn.execute(
            "SELECT id, body FROM posts WHERE group_id = ? AND status = 'published' ORDER BY created_at DESC LIMIT 2000",
            (g["id"],),
        ):
            slugged = posts.slug_of(p["body"])
            urls.append(f"{ctx.url}/{g['slug']}/posts/{p['id']}" + (f"-{slugged}" if slugged else ""))
    body = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    body += "".join(f"<url><loc>{escape(u)}</loc></url>" for u in urls[:50_000]) + "</urlset>"
    return Response(body, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})
