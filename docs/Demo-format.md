# Groups: sample data format 1 (the Demo module)

What Demo sends Groups' `POST /_studio/accounts/{account}/demo/load` in `records`. The common
fields and conventions are in `README.md`.

| Record | Fields |
| --- | --- |
| `staff` | `{key, name, email}`: staff who post. Groups gives them a profile; their posts and comments show the Host badge |
| `people` | `{key, name, email, created_at}`: the community. `key` is Contact's key for the same person |
| `groups` | `{key, name, slug, access, visibility, who_can_post, description, about, rules, products, created_at}`: `access` is `public`, `private` or `paid`; `products` the Members products that open a paid group, `{key, name}`, found through `refs` (`members.<key>`); `about` Markdown; `rules` a list of short lines |
| `memberships` | `{group, person, role, joined_at, source}`: `role` `host`, `moderator` or `member`; `source` `join`, `members` (Members added them for a purchase), `manual`… |
| `posts` | `{key, group, author, body, at, pinned}`: `body` Markdown |
| `comments` | `{key, post, author, body, at, parent}`: `parent` the comment it replies to (one level) |
| `likes` | `{target, person, at}`: `target` a post or comment key |
| `events` | `{key, group, title, description, starts_at, ends_at, location, going, created_at}`: `going` person keys |
| `deleted` | Person keys who have since deleted their profile: their posts stay, as "Deleted account", and their memberships end |

Nothing is emailed and nobody gets a notification: what's loaded is the past.

## What Groups does

An account counts as empty while it has no groups. With `replace`, its groups, people, posts and
everything hanging off them are removed first; pictures are left for the 30-day clean-up.

The sample people get Groups profiles under their own ids. When one of them first signs in through
StudioHub, Groups finds them by email and moves their posts, comments, likes and memberships to
their customer account, so Sarah (the member login) sees her own headstand post as hers.

## What Groups answers

`ids` has every staff, person, group, post, comment and event key; `counts` the groups, people,
posts, comments, likes and events; `warnings` paid groups whose Members products weren't in
`refs` (each is made private instead, or loses that product).
