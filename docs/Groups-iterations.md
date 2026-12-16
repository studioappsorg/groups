# Groups: Iteration Plan

> The numbers here (0.1 to 1.0) are build steps. All of them are in the first release, which is numbered 0.1.0, as with Members.

*Studio Apps · package `studioapps.groups` · repo `studioappsorg/groups` · getstudioapps.com/groups*
*Version 1 · 16 Dec 2026*

Companion to **Groups design doc.md** (version 2, 16 Dec). Where they differ, this plan wins.

## Conventions

Same stack and conventions as Members:

- SQLite per account folder (`<data>/<account>/groups/`).
- Server-rendered customer pages in `portal/` (as Members' member area) and a Preact staff app in `web/`.
- One top toolbar, linen/navy light and dark.
- One press of *play* (F5) in VS Code's Run and Debug, port 8150.
- Work on `0.x-Dev` branches, merge to `main` and tag each release. Merge PRs once checks pass, then run the Release workflow.
- `docs/Build-Status.md` records what's built and what's been checked, as in Members.

**Principles for the order**

- Every iteration ends with something usable end to end.
- Groups works **standalone**, always. Members, Bookings and StudioHub add to it but are never required for public and private groups.
- Reading comes before writing, and moderation comes before anything public is switched on for real.
- Access to paid groups always comes from Members' `members.check_access`, never from automations.
- Hosted-only parts come last.

---

## Before 0.1: dependency

**StudioHub F10, shared customer sign-in (`studioapps.customers`).** Groups uses it from 0.2. This plan assumes F10's library part is built first (design §16, question 1). Members moves to it at the same time, so members have one sign-in across Members, Groups and Bookings.

If F10 is delayed, 0.2 instead builds Groups' own customer sign-in behind the same interface, and moving to the library becomes part of 0.11.

---

## Overview

| Ver | Theme | Usable result |
|---|---|---|
| 0.1 | Foundation | Staff sign in and create groups with all their settings |
| 0.2 | Customer sign-in & public reading | Guests read a public group; a visitor signs up (16+) |
| 0.3 | Posts & comments | Members post with images, embeds and links, and comment |
| 0.4 | Joining & people | Join button, join-by-posting, requests, invites, People tab, roles |
| 0.5 | Paid & hidden groups | Course groups open to people with Members access; others get 404 |
| 0.6 | Moderation | Hold, report, queue, mute, ban, word filter, audit log |
| 0.7 | Notifications | Bell, immediate emails, digests |
| 0.8 | Events, files & discovery | Events tab, Bookings sessions, Files, About, Discover, search |
| 0.9 | Public reach & phone | RSS, sitemap, search-engine pages, PWA |
| 0.10 | Members side | Members shows the group everywhere a member would look |
| 0.11 | StudioHub contract 2 | Hub mode, customer paths, events and actions |
| 0.12 | Hosted & compliance | Report to Studio Apps, data export and deletion, terms |
| 1.0 | Hardening & release | Limits, docs, demo data, StudioHub catalog |

---

## 0.1: Foundation
**Goal:** the app runs, staff can sign in, and groups exist with every setting.

- Repo `studioappsorg/groups`, package `studioapps.groups`, address `/groups` added to `studio-checks`
- Layout as Members: `server/studioapps/groups/` (`api/`, `portal/`, `migrations/`), `web/`, `docs/`, `install/`, `scripts/`
- VS Code launch config: F5 sets up the environment, starts the server and opens the browser
- Staff login standalone (Owner and User), accounts, settings, backups, as in Members
- Tables: `groups`, `group_rules`, `group_products`, `memberships`, `mod_actions`
- Staff screens: group list, create and edit (access, visibility, who can post and comment, hold, 18+, rules, cover on R2, default notification level)
- Course groups default to Paid + Hidden; public groups are always Visible

**Done when:** staff can create a public, a private and a paid hidden group on a fresh install with F5, and the settings survive a restart and a backup restore.

---

## 0.2: Customer sign-in & public reading
**Goal:** anyone can read a public group, and a visitor can make an account.

- Customer sign-in from `studioapps.customers`: magic link or password, sessions, recovery; customers kept apart from staff
- Signup: email, 16+ confirmation (18+ for adult groups), terms acceptance, optional newsletter opt-in with timestamp
- Server-rendered group page and post view at `/groups/<group>` and `/groups/<group>/posts/<id>-<slug>`
- Feed for guests: pinned first, then newest; **Sign up to post** in place of the composer
- `can(viewer, action, group, [target])` in place from the start, with tests for every access and visibility combination
- Time zone detected automatically, as in Members

**Done when:** a guest on a phone reads a public group and a post, presses Sign up, confirms 16+, signs in by magic link and lands back on the same post; a private group shows only its listing card; a hidden group returns 404.

---

## 0.3: Posts & comments
**Goal:** members can talk.

- Composer: text (Markdown), Photo, Video link, File, and a placeholder for Link a lesson (finished in 0.10)
- Images: 1–4 grid with +N, resized variants on R2; files on R2 with signed downloads
- Link previews, fetched on the server with the same network guard as Members (`netguard`)
- **Video embeds:** YouTube (`youtube-nocookie.com`) and Vimeo links become a player that loads on press; one per post; comments show link previews
- Comments with one reply level, likes on posts and comments, @mentions
- Post card: See more, View N more comments, Like · Comment · Share (copy link)
- Edit and delete your own posts and comments; hosts can pin
- Optional *Most active* sort

**Done when:** a member posts text with three images, a YouTube link and a Vimeo private video link; both players load only on press; another member replies, mentions and likes; and the page has no requests to YouTube before play.

---

## 0.4: Joining & people
**Goal:** every way into a group works, and hosts can manage people.

- **Join** button for public groups
- **Joining by posting** (design §7.1): a post or reply in a public group joins the person if they're signed in, 16+ (18+ where needed), not banned and allowed to post. Reacting doesn't join. Source `post`, notification level Highlights, a one-time "You've joined" notice with Leave
- Private groups: Request to join (host approves) and email invites with expiring tokens
- People tab: search, badges, join date; promote to Host or Moderator, remove
- Leaving keeps posts under the person's name

**Done when:** a new customer replies in a public group without pressing Join and appears in People as joined by posting, with Highlights notifications; a banned person can't post or join; a request to a private group is approved; and an invite link joins a second person.

---

## 0.5: Paid & hidden groups
**Goal:** course groups open to exactly the people Members says should be there.

- Group settings: pick linked Members products (standalone: Members address and API key; hub mode in 0.11)
- First visit asks `members.check_access { email, product }` for each linked product; any yes (paid or free) creates the membership with source `members`
- 10-minute cache on the membership; nightly re-check of every active paid membership
- Access ended: membership `revoked`; their posts show **Deleted account** with no avatar or link; name restored if access returns
- Members unreachable: existing members read from the cache for up to 24 hours; nobody new gets in on a failed check
- Without Members, Paid can't be chosen
- Hidden + no access returns 404 on the page, API, search, RSS and sitemap
- **Open course** button links to the Members course

**Done when:** a member with a free course and one with a paid course both open its hidden group; a stranger gets 404; ending one member's access in Members (with the clock moved on) shows their posts as Deleted account after the nightly check, and giving it back restores their name; and stopping Members doesn't let anyone new in.

---

## 0.6: Moderation
**Goal:** a solo owner can keep a public group clean.

- New-member hold (default 1 post, on for public groups); held content shown only to its author and hosts
- Rate limits per account and IP; no links in a first post
- Report with a reason on any post or comment; hosts notified
- Moderation queue: held items, reports and join requests, with Approve, Remove, Dismiss, Mute, Ban
- Word filter per group or for all groups
- Soft delete, recoverable for 30 days, then purged
- Audit log of every action

**Done when:** a new member's first post waits in the queue and is approved; a reported comment is removed and appears in the audit log; a muted member can read but not post until the mute ends; and a purged post is gone after 30 days (clock moved on).

---

## 0.7: Notifications
**Goal:** people come back.

- Bell and notifications page: replies, mentions, new posts (All posts groups), host announcements
- Immediate emails for replies, mentions and host announcements
- Daily or weekly digest, chosen by the member
- Per-group level: All posts · Highlights · Off
- One-click unsubscribe per type, and a link to settings
- Email by Groups' own SMTP settings standalone; the shared mail setup in hub mode (0.11)
- Every notification filtered through `can()` before it's shown or sent

**Done when:** a reply and a mention each send one email and a bell item; a weekly digest lists only posts the reader may see; unsubscribing from digests stops them and nothing else; and a member removed from a group gets nothing more from it.

---

## 0.8: Events, files & discovery
**Goal:** the rest of the group page.

- Events tab: manual events, and sessions imported from Bookings with changes and cancellations kept in sync
- Online links shown only to members; times in the viewer's time zone; **I'm going**, sent back to Bookings
- **Next live session** banner; reminders 24 hours and 1 hour before
- Files tab (inside About on a phone) and About tab
- Discover: visible groups only, with search
- Search with SQLite FTS5 over posts and comments, filtered by access

**Done when:** a Bookings session appears in a course group's Events tab, moving it in Bookings moves it in Groups, and its reminder arrives; Discover never shows a hidden group; and search never returns a post the searcher can't open.

---

## 0.9: Public reach & phone
**Goal:** public groups bring in signups, and everything works on a phone.

- RSS per public group
- Sitemap of public groups and posts; titles and descriptions for search engines
- Phone layout from the mockup: group switcher, four tabs, floating + button
- PWA manifest, so it can be added to the home screen
- Desktop three-column layout: your groups, feed, About/Upcoming/Rules

**Done when:** a public group's RSS and sitemap list only public, published posts; a page validates for search engines; and the full join-post-reply flow works on a phone from the home screen icon.

---

## 0.10: Members side
**Goal:** members always know their course has a group. This iteration changes **Members** as well as Groups.

**In Groups**

- `GET /api/me/groups`: the customer's groups with name, cover, unread count and latest activity
- Group list API for Members' course settings picker
- **Link a lesson** in the composer, using Members' lesson picker; lesson cards respect the viewer's access

**In Members**

- Course settings: pick the group from a list when Groups is installed; the existing *Group link* field (`group_url`) stays for standalone
- Sales / buy page: "Includes a private group" in what you get
- Access and welcome email: **Join the group** beside the course link
- Member home: one-time "Your course has a group" card; then **My groups** with unread counts
- Every lesson: **Discuss in the group**; optional per-lesson thread address
- Lesson picker API for Groups
- All of these appear only while a group is linked

**Done when:** a member buys a course with a linked group and sees the group mentioned on the buy page, in the email, on their home page and in a lesson; one tap from each lands in the group; and a course without a group shows none of them.

---

## 0.11: StudioHub contract 2
**Goal:** Groups runs behind StudioHub like the other apps.

- Manifest: slug `groups`, roles Owner and User, `public_paths` (public groups, RSS, sitemap) and `customer_paths: ["/groups/"]`
- Staff from the hub's `X-Studio-*` headers; customers from `X-Studio-Customer*`; Groups' own sign-ins switched off in hub mode
- Hub calls at `/_studio/...` with signed tokens, as in Members
- Events, queued in the same transaction and sent to the hub: `group.joined`, `group.left`, `post.reported`
- Actions: `groups.add_person`, `groups.remove_person` (private groups only)
- `members.check_access` called through the hub in hub mode
- Shared mail setup for notifications
- Activity feed entries

**Done when:** behind a real StudioHub, one customer sign-in opens both the Members area and a course group; a `member.joined` automation adds the person to a private welcome group; and stopping automations doesn't change who can open a paid group.

**To be settled in the automations review:** whether Members adds events for access starting and ending, so Groups can update at once rather than at the next check.

---

## 0.12: Hosted & compliance
**Goal:** ready for hosted customers, and for the law.

- Hosted: "Report to Studio Apps" route on reports for serious matters
- Studio Apps support can view a reported thread, remove it, or suspend a group or install; logged in that business's audit log as Studio Apps
- Terms and rules pages; acceptable-use policy link on hosted
- Member data export (posts, comments, profile) and account deletion, with the choice to anonymise or remove posts
- 18+ groups enforced at join and post

**Done when:** a hosted report escalated to Studio Apps can be acted on and shows in the business's audit log; and a deleted account's posts are anonymised or removed as the member chose.

**Before hosted public groups go live:** check current eSafety guidance and get legal advice.

---

## 1.0: Hardening & release
**Goal:** safe to put in front of real communities.

- Limits: post length, images per post, upload sizes, groups per account
- Security review of access checks, embeds and link previews
- Demo module data: the sample yoga studio's public group, course group, posts and an event
- Docs: Guide, Developers, Build-Status
- StudioHub catalog entry and app tab; first release numbered 0.1.0

**Done when:** a fresh StudioHub install adds Groups from the catalog, the demo loads, and every earlier "done when" passes on the test server in hub mode and standalone.

---

## Cross-app dependencies

| App | What it needs | Needed by |
|---|---|---|
| studio-checks | `/groups` address in the shared list | 0.1 |
| StudioHub F10 | `studioapps.customers` library (shared customer sign-in) | 0.2 |
| Members | `members.check_access` (exists); API key access standalone | 0.5 |
| Bookings | Session list and change feed; RSVP endpoint | 0.8 |
| Members | Group picker, buy page, email, member home and lesson changes; lesson picker API | 0.10 |
| StudioHub | Contract 2 (exists); `customer_paths` in the gateway (F10); rename the design example to `groups.add_person` | 0.11 |
| Demo module | Groups sample data | 1.0 |

---

## Later (after 1.0)

- Reactions beyond Like
- Video uploads
- Web push notifications
- Polls
- Post scheduling for hosts
- Pages embed block
- DMs (only if customers ask)
