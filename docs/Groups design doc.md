# Groups — Design Doc

**Studio Apps · v1 design · December 2026**
*Version 2 · 16 Dec 2026 (replaces the 4 Dec doc)*
Author: Gavin Melhuish

Companion to **Groups-iterations.md**. Where the two differ, the iteration plan wins.

---

## What changed on 16 Dec

| Decision or change | Effect on the design |
|---|---|
| **Posting joins a public group** | Logged-in people don't need to press Join first. Writing a post or reply joins them, under set criteria (§7.1) |
| **Video is embed-only** | YouTube and Vimeo links show as an embedded player. No video uploads in v1 (§6.1) |
| **Free courses unlock groups** | Any access in Members unlocks a linked group, whether paid or free (§11.2) |
| **Each business moderates its own groups** | Studio Apps steps in only on reports on hosted. Legal advice before hosted public groups launch (§10) |
| **One sign-in with Members** | Groups uses the shared customer sign-in, the same as Members and Bookings (§11.1) |
| **Members tells members about the group** | Sales page, welcome email, member home, lessons (§11.2) |
| **StudioHub automations exist now** | Groups publishes events and offers actions under contract 2 (§11.6) |
| **Members checks access directly** | Groups asks Members with `members.check_access` and doesn't rely on automations for access (§13) |
| **App names** | BookingStudio is now **Bookings** and ClientStudio is now **Contact** |

---

## 1. Purpose

Groups is a community app for small businesses, consultants and course creators. It gives each business its own groups. These can be public groups that attract signups, or private and hidden groups for courses and paying members. Members get a familiar feed of posts, comments and reactions.

It follows the Studio Apps principle: **everything you need and nothing you don't**. Each install is a single business's community. Its members, posts and rules belong to that business, and there is no platform algorithm and no shared network.

### Goals

- Public groups that anyone can read and that turn readers into signups.
- Private and paid groups for course participants and members, with access decided by Members.
- A post feed people already know how to use, which works well on a phone.
- Moderation tools a solo owner can actually keep up with.
- Email notifications good enough to keep a group active.

### Non-goals (v1)

- **Federation / ActivityPub.** Dropped because there are too many unknowns. Groups are self-contained on each install.
- A decentralised network or a central server linking communities.
- Direct messages and real-time chat.
- Gamification: points, levels and leaderboards.
- Video uploads. Videos are YouTube or Vimeo embeds.
- Native mobile apps. v1 is a responsive web app, installable as a PWA.
- Algorithmic ranking of the feed.

---

## 2. Where Groups fits

| App | Relationship to Groups |
|---|---|
| **StudioHub** | Staff sign-in and roles; the shared customer sign-in in hub mode; automations; Groups opens as a hub tab |
| **Members** | Decides who may open paid and course groups (paid or free products); tells members their course has a group; posts can link to lessons |
| **Campaign** | Receives new signups (explicit opt-in only) and join events, through StudioHub automations |
| **Bookings** | Supplies live sessions shown in a group's Events tab and the feed |
| **Contact** | New members can create or update contacts, through automations |
| **Pages** | Later: an embed of a public group's latest posts or a "Join the group" block |

Groups **replaces the per-course message board** previously planned inside Members. Members keeps the course content; discussion lives in Groups.

---

## 3. Concepts

- **Group:** a space with a feed, events, people and settings.
- **Customer:** anyone with a customer sign-in. The same sign-in works in Members, Groups and Bookings.
- **Member:** a customer who has joined a group.
- **Guest:** a visitor who isn't signed in. Guests can read public groups only.
- **Staff:** the business's Owner and Users, signed in through StudioHub (or Groups' own staff login when standalone). Staff and customers never share a session.
- **Post:** a top-level item in the feed: text plus optional images, a video embed, a link preview, a file or a linked lesson.
- **Comment:** a reply to a post, with **one level** of replies to comments.
- **Reaction:** a single "Like" in v1, which leaves room for a small reaction set later.
- **Event:** a scheduled session, from Bookings or added manually.

---

## 4. Group settings

Every group has two independent settings.

### 4.1 Access: who can read and join

| Access | Read | Post / comment | Join |
|---|---|---|---|
| **Public** | Anyone, including guests | Members only (account required) | Join button, or automatically on first post or reply (§7.1) |
| **Private** | Members only | Members only | By request (host approves) or invite |
| **Paid** | Members only | Members only | Access to a linked Members product, paid or free |

"Paid" means *access comes from Members*. A free course in Members unlocks its group the same way a paid one does.

### 4.2 Visibility: whether the group can be seen at all

| Visibility | Behaviour |
|---|---|
| **Visible** | Listed in Discover. Private and paid groups show only name, cover, description and a **Request to join** or **Get access** button. |
| **Hidden** | Not listed, not searchable, not indexed. Its URL returns **Not found** (never "Access denied"), so it doesn't confirm the group exists. It appears only after sign-in, for people with access. |

Public groups are always Visible. **Course groups default to Paid + Hidden.**

### 4.3 Posting permissions

- **Who can post:** everyone, or hosts only (an announcement-style group). Members can still comment unless that's turned off.
- **Who can comment:** members, or nobody (an announcements-only group).
- **New member posts:** published straight away, or held for approval (see §8).

### 4.4 Other settings

Name, URL slug, cover image, short description, About text, group rules (an ordered list), 18+ only, linked Members products, and a default notification level for new members.

---

## 5. Roles

Staff roles come from StudioHub at app level (or Groups' own staff login when standalone). Group roles are per group.

| Role | Scope | Can |
|---|---|---|
| **Owner** | App (staff) | Everything, including critical/system settings (email, integrations) |
| **User** | App (staff) | Everything except critical/system settings (matches Members) |
| **Host** | Group | Post as host, pin, approve, remove content, manage people, edit group settings |
| **Moderator** | Group | Approve, remove, mute and ban within the group; can't change settings |
| **Member** | Group | Post, comment, react and report, per the group's permissions |
| **Guest** | — | Read public groups; prompted to sign up for anything else |

Staff are hosts of every group. A customer can be made a Host or Moderator of a group, e.g. a teaching assistant. Hosts show a **Host** badge on their posts and comments.

---

## 6. Screens

The feed layout is settled; see the *Groups — group feed mockup* for desktop and phone.

### 6.1 Group feed (Feed tab)

- **Header:** cover, a lock icon with access type and member count, group name, and actions (**Open course** when the group is linked to a Members product, **Invite**, **Join** or **Get access**).
- **Tabs:** **Feed · Events · People · Files · About** on desktop. On a phone it's **Feed · Events · People · About**, with Files inside About.
- **Next live session** banner when an event is upcoming.
- **Composer:** "Write something to the group…" with Photo, Video link, File and **Link a lesson**. For guests it's replaced by **"Sign up to post"**.
- **Pinned posts** first, then newest first. An optional **Most active** sort.
- **Post card:** author, Host badge, time, text cut at a few lines with **See more**, media, reaction and comment counts, and **Like · Comment · Share** (Share copies the link).
- **Media:** a 1–4 image grid with a +N overlay; a video embed; a link preview; a file; or a linked lesson card.
- **Video embeds:**
  - A pasted YouTube or Vimeo link (in the Video link box, or anywhere in the text) becomes an embedded player inside the post. It shows the thumbnail until someone presses play.
  - YouTube plays from `youtube-nocookie.com`, so nothing is set until someone presses play.
  - Vimeo private videos restricted to the business's domain work, the same as Members' recordings.
  - One embed per post. Any further video links show as normal link previews.
  - Comments show video links as link previews, not players.
- **Comments:** the latest 1–2 inline with **View N more comments**, one reply level, @mentions and likes on comments.
- **Desktop:** your groups on the left, the feed in the middle, and About, Upcoming and Rules on the right.
- **Phone:** a group switcher in the top bar (☰ plus the group name dropdown), a single column and a floating **+** post button.

### 6.2 Post view

A single post with the full thread. It has its own URL, used for sharing and notifications, and public posts are server-rendered for search engines.

### 6.3 Events tab

Upcoming and past sessions with date, time in the viewer's time zone (detected automatically, as in Members), location or online link (shown to members only) and an **I'm going** button. Events come from Bookings or are added by hand.

### 6.4 People tab

Member list with search, Host and Moderator badges and join date. Hosts can promote, mute, remove or ban from here.

### 6.5 Files tab

Files attached to posts in the group, newest first. They link back to their post.

### 6.6 About tab

Description, rules, access and visibility shown in plain words ("Private · visible to members only"), how to join, and hosts.

### 6.7 Discover

Visible groups only, with search. Guests see public groups and the listing cards of visible private or paid groups.

### 6.8 Moderation queue

Held posts and comments, reports and join requests, each with Approve, Remove, Dismiss, Mute or Ban.

### 6.9 Group settings

Everything in §4, the hosts and moderators, and the linked Members products.

### 6.10 Notifications

The bell lists replies to your posts, replies to your comments, @mentions, new posts in groups you've set to "All posts", host announcements and event reminders.

---

## 7. Public groups and signup

- Public posts are **server-rendered** with clean URLs (`/groups/<group>/posts/<id>-<slug>`), proper titles and descriptions, and appear in the sitemap. That's the SEO reason for making them readable.
- Any attempt to post, comment or react prompts an inline **Sign up**: email plus a magic link or password, then straight back to the post the person was on. Profile details are asked for later.
- Signup creates a **customer account** in the shared sign-in (§11.1). The same account works in Members and Bookings, and unlocks paid and private groups later. There's no separate account per group.
- An optional, explicit **newsletter opt-in** at signup can send the contact to Campaign. Consent is recorded with a timestamp.
- **Age confirmation (16+)** at signup, plus terms acceptance (see §10).
- Each public group has an **RSS feed** for extra reach without federation.

### 7.1 Joining by posting

A signed-in customer who writes a **post or reply** in a public group they haven't joined is **joined automatically**. They don't have to press Join first.

All of these must be true:

1. The group is **Public**. Private and Paid groups never auto-join; Paid access always comes from Members.
2. The person is **signed in** and has **confirmed they're 16+** (18+ where the group requires it).
3. They **aren't banned** from the group.
4. **Members can post** (or comment, for a reply). In a hosts-only group there's nothing to join through.

What follows:

- Reacting and reading don't join anyone.
- If the group's **new-member hold** is on (§8), the post goes to the moderation queue as usual, and the person is still joined.
- The new member appears in People, with `source = post`.
- Their notification level is **Highlights** (host posts and replies to them), not the group's default, so joining by accident doesn't flood their inbox.
- A small notice under their first post says "You've joined *Group name*", with a link to notification settings and **Leave**.
- Leaving keeps their posts under their name.
- Groups records a `group.joined` event, the same as a Join button press.

---

## 8. Moderation and spam

Account-to-post blocks drive-by spam on public groups but isn't enough on its own.

- **New-member hold:** a member's first N posts or comments (default 1) go to the moderation queue. This is per group, and on by default for public groups.
- **Rate limits** on posts, comments and signups per account and per IP.
- **Link limits** for new members, e.g. no links in a first post.
- **Report** on any post or comment, with a reason, sent to the queue. Hosts get a notification.
- **Actions:** remove content, mute for a set time (can read but not post), remove from the group, or ban (by account; email and IP recorded).
- **Word filter:** an optional list of blocked words or phrases that sends content to the queue.
- **Audit log:** each moderation action is recorded with who did it, what and when.
- Removed content is soft-deleted, so it's hidden but recoverable for 30 days, then purged.

---

## 9. Notifications

Notifications decide whether a group stays active, so they're a v1 priority.

- **In-app:** the bell and a notifications page.
- **Email:**
  - Immediate for replies, @mentions and host announcements.
  - A **digest** (daily or weekly, chosen by the member) of new posts in their groups.
  - Event reminders 24 hours and 1 hour before.
- **Per-group level:** All posts · Highlights (host posts and replies to me) · Off.
- Emails go out through the shared Studio Apps mail setup behind StudioHub, or Groups' own SMTP settings standalone, as Members does. They're sent from the business's own domain.
- Every email has one-click unsubscribe for that type and a link to notification settings.
- **Web push** for the PWA is optional in v1 and can follow later.

---

## 10. Compliance (Australia first)

- **Social media minimum age:** a service whose significant purpose is online social interaction may be treated as an age-restricted social media platform. v1 includes 16+ age confirmation at signup, states it in the terms, and lets owners make a group 18+. Before hosted public groups launch, check the current eSafety guidance and get legal advice.
- **Online Safety Act:** each install's owner is the service provider. Groups supplies what they need: clear terms and rules, reporting on every post, a responsive moderation queue, removal tools and an audit log.
- **Digital Duty of Care (pending):** watch for the final rules and the small-business exemption. Keep moderation and reporting easy to evidence.
- **Moderation responsibility (decided 16 Dec):** each business moderates its own groups.
  - **Self-hosted:** Studio Apps has no role. The business is the operator.
  - **Hosted:** Studio Apps is the host, so it can act on reported content in any customer's community.
    - The hosted terms include an acceptable-use policy.
    - Every report page has a "Report to Studio Apps" route for serious matters.
    - Studio Apps support can view a reported post and its thread, remove it, or suspend a group or install. Every such action is in that business's audit log, marked as Studio Apps.
    - Studio Apps doesn't routinely browse customer communities.
  - **Get legal advice before hosted public groups launch.**
- **Privacy:** members can download their data and delete their account. Deleting an account removes the profile and either anonymises or removes posts, as the member chooses where the law allows.

---

## 11. Integrations

### 11.1 StudioHub and sign-in

**Staff.** Behind StudioHub, staff sign in through the hub, which sends Groups the account and person in `X-Studio-*` headers, the same as Members. Standalone, Groups has its own staff login.

**Customers (decided 16 Dec).** People sign in to Groups with the **same customer sign-in as Members**:

- **Hub mode:** the hub runs the shared customer sign-in (`studioapps.customers`, StudioHub F10). Groups declares `customer_paths: ["/groups/"]` in its manifest. The gateway passes `X-Studio-Customer`, `X-Studio-Customer-Email` and `X-Studio-Customer-Name`, and Groups switches its own customer sign-in off.
- **Standalone:** Groups runs the same `studioapps.customers` library itself, with its customers in its own folder.
- **Until F10 exists:** Members has its own separate member sign-in today. Groups is built on `studioapps.customers` from the start, and the plan makes F10 a dependency, so Members and Groups move to the shared sign-in together (see the iteration plan).

**Contract 2.** Groups ships a manifest (slug `groups`, roles Owner and User, `public_paths` for public groups, RSS and the sitemap), publishes events to the hub and answers hub actions at `/_studio/...` with signed tokens, as Members does (§11.6).

Address: `/groups`, behind the shared Caddy edge.

### 11.2 Members

Members is the source of truth for access.

**Access**

- A group's settings list the Members products that unlock it. Any product counts, whether paid or free, a course, a membership or a promotional pack.
- Groups asks Members `members.check_access { email, product }` (that action already exists) rather than relying on automations (§13).
- When access ends, Groups marks the membership `revoked`. Their posts and comments stay, but the author shows as **Deleted account** (no avatar or profile link) to everyone. If access is given again, their name is restored.

**Telling members there's a group (decided 16 Dec)**

Members shows the group at the points where a member is most likely to use it. These only appear while a course or product has a linked group.

| Where in Members | What the member sees |
|---|---|
| **Sales / buy page** | "Includes a private group" in the list of what you get |
| **Access / welcome email** | A **Join the group** link beside the course link |
| **Member home** | A one-time card, "Your course has a group", the first time they sign in after getting access. Then the group sits in **My groups** with an unread count |
| **Inside the course** | **Discuss in the group** on every lesson. A lesson can link to its own thread if the owner sets one |
| **Course settings** | Owner picks the group from a list (Groups installed) or pastes its address (standalone, as today's *Group link* field) |

**APIs Groups provides to Members**

- **My groups:** `GET /api/me/groups` returns the customer's groups with name, cover, unread count and latest activity, for the member home.
- **Group list:** for the course settings picker, returning id, name, address and access type.
- **Lesson thread:** a lesson can store a post address; Groups needs nothing extra for this.

**APIs Members provides to Groups**

- `members.check_access` (exists).
- A lesson picker for **Link a lesson**, returning the lesson title and URL. The link respects the viewer's access.
- On a group page, **Open course** links to the matching Members course.

**Suggested for the automations review:** Members events for access starting and ending (today it has `member.joined`, `member.left`, `sale.paid`, `sale.refunded`, `course.completed` and `question.asked`). They'd let Groups update a membership the moment access changes, instead of at the next check.

### 11.3 Campaign

Through StudioHub automations, not direct calls:

- `group.joined` and `group.left` can enrol people in a sequence, e.g. a welcome series for a public group.
- A signup with the newsletter opt-in can add the contact to a list. Without opt-in, nothing goes to Campaign.

### 11.4 Bookings

- Imports sessions as group events and keeps changes and cancellations in sync.
- Attendance (**I'm going**) can be sent back to Bookings.

### 11.5 Pages

Later: an embed block showing a public group's latest posts with a **Join the group** button.

### 11.6 Events and actions (contract 2)

Kept small until the automations review across all apps. Names are hard to change once people build automations on them.

**Events**

| Event | When |
|---|---|
| `group.joined` | Someone joins, by any route (button, post, invite, approval, Members access) |
| `group.left` | Someone leaves, is removed, or loses access |
| `post.reported` | A post or comment is reported |

**Actions**

| Action | Does |
|---|---|
| `groups.add_person { email, group }` | Adds a customer to a private group (e.g. a welcome automation) |
| `groups.remove_person { email, group }` | Removes them |

Paid groups never depend on these actions: access always comes from `members.check_access`. The hub design's example (§6.5 New member) uses `group.add_person`, so that example should be updated to `groups.add_person`, the same `<app>.<action>` form as `members.give_access`.

---

## 12. Data model (SQLite)

Stored per account at `<data>/<account>/groups/`, as with every Studio app. Sign-in data stays in the app's folder, or in the hub.

| Table | Key fields |
|---|---|
| `groups` | id, slug, name, description, about, cover_asset, access (public/private/paid), visibility (visible/hidden), who_can_post, who_can_comment, hold_new_posts, hold_count, adult_only, default_notify, created_at |
| `group_products` | group_id, product_id (Members product) |
| `group_rules` | id, group_id, position, text |
| `memberships` | group_id, customer_id, role (host/moderator/member), status (active/pending/muted/banned/removed/revoked), source (join/post/invite/members/manual), muted_until, notify_level, access_checked_at, joined_at |
| `posts` | id, group_id, author_id, body (Markdown), status (published/held/removed), pinned, embed (JSON: provider, id, thumbnail), link_preview (JSON), lesson_ref (JSON), event_id, created_at, edited_at, removed_at, removed_by |
| `post_media` | id, post_id, kind (image/file), asset_key, width, height, position |
| `comments` | id, post_id, parent_id (null or one level), author_id, body, status, created_at, edited_at, removed_at |
| `reactions` | target_type (post/comment), target_id, customer_id, kind, created_at |
| `mentions` | target_type, target_id, customer_id |
| `events` | id, group_id, source (bookings/manual), external_id, title, starts_at, ends_at, timezone, location, online_url |
| `event_rsvps` | event_id, customer_id, status |
| `reports` | id, target_type, target_id, reporter_id, reason, note, escalated (to Studio Apps), status, resolved_by, resolved_at |
| `mod_actions` | id, group_id, actor_id, actor_kind (staff/host/studioapps), action, target_type, target_id, detail, created_at |
| `notifications` | id, customer_id, kind, ref (JSON), read_at, emailed_at, created_at |
| `invites` | id, group_id, email, token, created_by, expires_at, accepted_at |
| `blocked_words` | id, group_id (null = all groups), phrase |
| `hub_events` | the outgoing event queue, as in Members |

Notes:
- Customers live in the shared customer sign-in. Groups keeps only a cached profile (display name, avatar).
- Images and files go to **Cloudflare R2**, the same as Members. Images get resized variants. No video files are stored.
- Full-text search uses **SQLite FTS5** over posts and comments, filtered by the viewer's access.

---

## 13. Access checks

One function decides every read and write: `can(viewer, action, group, [target])`.

- Hidden group plus no access means **404**, everywhere: the page, the API, search, RSS and the sitemap.
- Guests can read published posts in public groups only. Held and removed content is never shown to them.
- **Paid groups:**
  - On first visit, Groups asks Members `members.check_access` for each linked product. Any yes grants access and creates the membership (`source = members`).
  - The answer is cached for 10 minutes on the membership (`access_checked_at`).
  - A nightly job re-checks every active paid membership. People who no longer have access become `revoked`, which shows their posts as **Deleted account**.
  - **If Members can't be reached:** existing members keep reading from the cache for up to 24 hours; new people are told to try again shortly. Access is never granted on a failed check.
  - If Members isn't installed, Paid groups can't be created; Private groups with invites still work.
- Automations can add or remove people from **private** groups, but never decide paid access, because a paused automation ignores events.
- Notifications, digests and search results are filtered through the same check before sending or showing.

---

## 14. Technical notes

- Repo **`studioappsorg/groups`**, Python package **`studioapps.groups`**, laid out like Members:
  - `server/studioapps/groups/` (FastAPI app, `api/`, `portal/` for the server-rendered customer pages, `migrations/`, `hub.py`, `hubevents.py`, `automation.py`)
  - `web/` for the staff screens (Preact)
  - `docs/` (this doc, the iteration plan, Build-Status, Guide, Developers)
  - `install/` and `scripts/`
- Runs from VS Code's Run and Debug with one press of play (F5), with no second terminal. Suggested port **8150**, alongside Members on 8140.
- Address `/groups`, behind the shared Caddy edge, on self-hosted and hosted installs.
- Public and member pages are server-rendered. Interactions such as reacting, commenting and loading more posts use a small amount of progressive JavaScript.
- Video embeds are recognised on the server from the link (YouTube and Vimeo patterns). The player iframe loads only on press.
- Responsive layout plus a PWA manifest, so it can be added to the home screen.
- Light and dark themes in the Studio Apps standard colours: linen light and navy dark.
- Loads the sample yoga studio from the Demo module, with a public group, a course group and posts.
- MIT-licensed open source. Hosted additions go through the shared proprietary library layer.

---

## 15. v1 scope checklist

**In v1**
- [ ] Group create and edit: access, visibility, posting and comment permissions, hold setting, rules, cover, linked products
- [ ] Feed with pinned posts, newest first, and an optional Most active sort
- [ ] Posts with text, images (grid), YouTube/Vimeo embed, link preview, file and linked lesson
- [ ] Comments with one reply level, likes and @mentions
- [ ] Joining by Join button, by posting in a public group (§7.1), by request, by invite and through Members
- [ ] Events tab and Next session banner (Bookings plus manual)
- [ ] People, Files and About tabs
- [ ] Discover (visible groups only)
- [ ] Guest reading of public groups, inline signup, 16+ confirmation and opt-in
- [ ] Shared customer sign-in (`studioapps.customers`), standalone and in hub mode
- [ ] Hidden groups returning 404 to anyone without access
- [ ] Members integration: `members.check_access`, nightly re-check, Deleted account, My groups API, group picker, lesson picker, Open course
- [ ] Members changes so members know there's a group (§11.2)
- [ ] Moderation queue, reports, mute, remove, ban, word filter and audit log
- [ ] Hosted: "Report to Studio Apps" and support actions, logged
- [ ] In-app notifications plus email (immediate, digest, event reminders)
- [ ] RSS per public group, sitemap and server-rendered public pages
- [ ] Contract 2 manifest, events and actions (§11.6)
- [ ] Phone layout and PWA
- [ ] Member data export and account deletion

**Later**
- [ ] Reaction set beyond Like
- [ ] Video uploads
- [ ] Web push notifications
- [ ] Polls
- [ ] Post scheduling for hosts
- [ ] Pages embed block
- [ ] DMs (only if customers ask)

---

## 16. Open questions

1. **Shared customer sign-in timing:** StudioHub F10 (`studioapps.customers`) isn't started. Build it just before Groups, or let Groups ship with its own customer sign-in first and move later, as Members did? The plan assumes F10 first.
2. **Members access events:** add events for access starting and ending in the automations review (§11.2)?

---

## 17. Decisions

- **Revoked access (4 Dec 2026):** posts and comments remain; the author is shown as **Deleted account**.
- **Build order (4 Dec 2026):** Groups is built **after Members**.
- **Members dashboard (4 Dec 2026):** Members has a member dashboard showing courses, links to active groups, a meeting timetable and other resources. Groups supplies the **My groups** API for it (§11.2).
- **Groups replaces the course board (7 Dec 2026):** the per-course message board is removed from Members.
- **Joining public groups (16 Dec 2026):** posting or replying joins automatically, under the criteria in §7.1.
- **Video (16 Dec 2026):** YouTube and Vimeo links display as embeds. No uploads in v1.
- **Free courses (16 Dec 2026):** any Members access, paid or free, unlocks a linked group.
- **Moderation (16 Dec 2026):** each business moderates its own groups; Studio Apps can act on reports on hosted. Legal advice before hosted public groups launch.
- **Sign-in (16 Dec 2026):** Groups uses the same customer sign-in as Members. Members makes members aware that a course has a group (§11.2).
