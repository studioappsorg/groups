# For other apps

The staff API is at `/api/v1/`, documented at `/api/docs`. Make a key in **Settings > API keys** and send it as `Authorization: Bearer <key>`.

## The community's addresses

On an install of its own the community is at `/g/` (the first account; others at `/a/<account id>/g/`). Behind StudioHub it's `/groups/g/`.

| Address | What it is |
|---|---|
| `/g/` | Discover: visible groups, with search |
| `/g/<group>` | A group's feed (`?sort=active` for Most active). Tabs: `/events`, `/people`, `/files`, `/about`; hosts also `/queue` |
| `/g/<group>/posts/<id>-<words>` | One post. Public posts are server-rendered for search engines |
| `/g/<group>/rss` | RSS of a public group's latest posts |
| `/g/sitemap.xml` | Public groups and their posts |
| `/g/signup?next=<path>`, `/g/signin?next=<path>` | Signing up and in (on an install of its own) |
| `/g/invite/<token>` | An invitation |

A hidden group, and everything in it, answers Not found to anyone who can't open it: the page, its RSS, search and the sitemap.

## StudioHub (contract 2)

- **Staff** sign in through the hub (`X-Studio-*`). **Customers** sign in with the hub's customer sign-in: `/g/` is a customer path, so the gateway names them in `X-Studio-Customer`, `-Email`, `-Name` and `-Csrf`, and Groups' own customer sign-in is off. Changes from a signed-in customer need `X-CSRF-Token`, which the page's script adds.
- **Events:** `group.joined` (`how`: join, post, invite, members, manual, request), `group.left` (`how`: left, removed, banned, revoked), `post.reported`.
- **Actions** (private groups only):

| Action | Input | Returns |
|---|---|---|
| `groups.add_person` | `email`, `group` (id or address) | `added`, `waiting` (they haven't signed in yet: they're added when they do) |
| `groups.remove_person` | `email`, `group` | `removed` |

- **Answers:** `groups.list` (for Members): the account's groups with `id`, `slug`, `name`, `access`, `visibility` and `url`.
- **Asks:** paid groups ask Members `access.check` `{email, product}` through the hub, expecting `{"has_access": true|false}`. A group's classes come from Bookings: `classes.types` (for its settings) and, every 15 minutes, `classes.upcoming` for six weeks, matched by each class's `type_id` (Bookings 0.30.0).

## Paid groups on an install of their own

Groups asks Members' API with a read-only Members key (**Settings > Members**): `GET <members>/api/v1/members?q=<email>&product=<id>`. A yes is trusted for 10 minutes; everyone is checked again nightly.

## Hosting

| Variable | For |
|---|---|
| `GROUPS_S3_ENDPOINT`, `_BUCKET`, `_REGION`, `_ACCESS_KEY`, `_SECRET_KEY` | Picture and file storage for accounts without their own, each under its account id |
| `GROUPS_SUPPORT_EMAIL` | Studio Apps support's address, on the hosted service (the hub's `STUDIOHUB_SUPPORT_EMAIL`). Escalated reports are emailed there, the report form offers *Tell Studio Apps too*, and when support is let into an account its removals and suspensions are logged as Studio Apps. Leave it empty on your own install |
| `GROUPS_MAX_GROUPS` | How many groups an account may have (100) |
| `GROUPS_ALLOW_PRIVATE_LINKS=1` | Let link previews read private addresses (only for trying things out on your own machine) |
