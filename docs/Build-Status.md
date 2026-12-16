# Groups: Build Status

What's built and checked, step by step through [Groups-iterations.md](Groups-iterations.md), and where it differs from the plan. 0.1.0 was released for testing on 16 Dec 2026, with steps 0.1 to 0.11; the rest follow in later releases.

*Last updated 16 Dec 2026 (0.5.0).*

## How it's checked

- **Server tests** (`server/tests`, 81): every "done when" below that can be checked without another app, end to end through the pages, plus the staff API, backups, hub mode and hardening tests kept from Members.
- **Behind a real StudioHub and Caddy 2.10** (`server/tests/live`, 9): the hub provisions the account; a guest reads a public group; a customer signed in with **the hub's customer sign-in** confirms their age, posts and is joined; the gateway refuses a change without the customer's token; `group.joined` reaches the hub's activity feed; a hub automation runs `groups.add_person` and the person is in the private group when they first sign in.
- **In a browser** (Chrome, by hand): the feed, a post, Discover, sign-up, a private group's card, About and Events, on a desktop and a phone. No page makes any request to another site: no YouTube or Vimeo before play, video pictures are kept here.
- `ruff`, `mypy --strict`, the web app's `tsc` and build, the installer dry run (as CI runs them).

## Step by step

| Step | State | Notes |
|---|---|---|
| 0.1 Foundation | ✅ Built | Forked from Members' foundation: staff login, accounts, settings, backups, installer, CI, F5 on port 8150. Groups with every setting, rules, linked products, covers. Course groups start Paid + Hidden ("For a course" in Make a group); public groups are always visible |
| 0.2 Customer sign-in & public reading | ✅ Built | On `studioapps.customers` (common 0.6.0) from the start. Sign up with 16+, terms and an optional newsletter opt-in (kept with its time); magic link back to the same page; passwords. `access.can()` decides everything |
| 0.3 Posts & comments | ✅ Built | Pictures (1–4 grid, +N; up to 10), files, link previews through the network guard, YouTube (nocookie) and Vimeo (private hash kept) players loaded on press, comments with one reply level, likes, @mentions, edit, delete, pin, Most active. Link a lesson came with 0.10 |
| 0.4 Joining & people | ✅ Built | Join; joining by posting (design §7.1: Highlights, a one-time notice with Leave); requests; email invites (14 days); People tab with host, moderator, mute, remove, ban |
| 0.5 Paid & hidden | ✅ Built | Members asked on each visit (10-minute trust), nightly re-check, revoked shows Deleted account, name restored when access returns, 24-hour grace when Members is down, nobody new on a failed check. Hidden: 404 on page, RSS, search, sitemap. Behind StudioHub it asks Members `access.check` (Members 0.13.0) |
| 0.6 Moderation | ✅ Built | Hold for new members (default 1), held content seen only by its author and hosts, reports, Queue, mute, ban, word filter (all groups), soft delete purged after 30 days, audit log. Per-group word lists: not yet (all groups only) |
| 0.7 Notifications | ✅ Built | Bell, immediate emails (replies, mentions, announcements), daily/weekly digest, per-group All · Highlights · Off, one-click unsubscribe per kind, all filtered through `can()` |
| 0.8 Events, files & discovery | ✅ Built (0.2.0) | Manual events, I'm going, Next live session banner, 24 h and 1 h reminders, Files, About, Discover, FTS5 search filtered by access. **Classes from Bookings** (behind StudioHub): a group picks Bookings class types; every 15 minutes their classes come in, move when moved (reminders sent again) and are marked cancelled when gone. Needs Bookings 0.30.0 |
| 0.9 Public reach & phone | ✅ Built | RSS, sitemap, titles, descriptions, canonical links and schema.org data on public posts, PWA manifest, phone layout (group switcher, four tabs, + button), three columns on a desktop |
| 0.10 Members side | ✅ Built (0.3.0, Members 0.13.0) | Groups: `groups.list`, `/g/me/groups`, **Link a lesson** in course groups (Members' `lessons.find`). Members 0.13.0: group picker on a course, "Includes a private group" on the buy page, the group in the email, a one-time home card and Your groups, Discuss in the group on every lesson (with an optional per-lesson thread). **Not yet:** unread counts on Members' home page (waits for Members to move to the shared customer sign-in) |
| 0.11 StudioHub contract 2 | ✅ Built | Manifest with `customer_paths: ["/g/"]`, staff and customers from the gateway, events, actions, answers, the hub's mail, signed `/_studio/` calls |
| 0.12 Hosted & compliance | ✅ Built (0.4.0) | Data download, account deletion (keep as Deleted account, or remove), 18+ groups enforced, terms page. Staff **Reports** page (every group, with the thread; remove or dismiss), **suspend** a group (Not found to all but staff), *Tell Studio Apps too* emails `GROUPS_SUPPORT_EMAIL`; support, let in by the owner from StudioHub, acts as "Studio Apps" in the moderation log, and only support can bring back a group it suspended |
| 1.0 Hardening & release | 🟡 Groups side built (0.5.0) | Limits (posts, comments, pictures, uploads, request size, groups per account), [security review](Security-Review.md) with its fixes, demo loader ([format](Demo-format.md)). **Waiting on other repos:** the Demo module's Groups exporter (studioappsorg/demo, prepared) and the StudioHub catalog entry; then 1.0.0 |

## Different from the plan

- **The community is at `/g/`** (`/groups/g/<group>` behind the hub), not at the app's root. The staff app is at the root, and the gateway needs customer pages under their own path, so `/groups/<group>` would have clashed with staff screens.
- **Staff are hosts by email:** a customer whose email is one of the account's staff hosts every group. Staff and customer sessions stay separate.
- **Paid groups on an install of their own** ask Members' existing API with a read-only key (`GET /api/v1/members?q=&product=`), so Members needed no change for that.
- **A new member's link in a first post** is held for a host rather than refused.
- **Behind the hub, forms send the customer's token as a header** (the gateway requires it), which the page's script does. Without JavaScript, signed-in customers can read behind the hub but not post.
- **Hosts and staff don't auto-join** a group by posting: they're already hosts.

## Waiting on other repos

| Repo | What | For |
|---|---|---|
| members | Moving members to the shared customer sign-in, so Members' home page can show unread counts from Groups | 0.10 unread counts |
| bookings | 0.30.0: `classes.types`, and `type_id` on `classes.upcoming`, both answered for Groups. "I'm going" isn't sent back: booking stays with Members | 0.8 Bookings classes |
| studio_hub | Design example renamed `groups.add_person`; catalog entry | 0.11, 1.0 |
| demo | 0.2.8: Groups' exporter and `content/groups.yaml` (Studio News, Members' Circle), format `docs/formats/groups.md` | 1.0 demo |
