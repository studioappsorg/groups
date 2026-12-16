# Groups: security review (1.0)

*16 Dec 2026, Groups 0.5.0.* What was checked before Groups goes in front of real communities, what
was found, and what was changed. The tests named are in `server/tests/`.

## Who can see and do what

Every community route decides with `access.can()` / `access.why()` (design §7.1), from one
`Viewer`: the person, their memberships, and whether their email is one of the business's staff.

| Checked | Result |
| --- | --- |
| Hidden groups | 404 to anyone not in them, the same answer as a group that doesn't exist; left out of Discover, search, the sitemap and RSS |
| Private and paid groups | Posts, comments, files, pictures, people and events only to members; a paid group asks Members (10-minute trust, nightly recheck, revoked members become "Deleted account") |
| Suspended groups (0.4.0) | 404 to everyone but staff; out of Discover, sitemap, RSS and `groups.list` |
| Pictures and files (`/g/m/…`) | Served only to someone who may read what they belong to; held posts only to their author and moderators; public caching only for public groups |
| Search | Only from groups the searcher may read |
| Moderation | Queue, removing, muting, banning and roles need moderator or host; a moderator can't change a host |
| Events | Online links only to members; adding and cancelling need a host |
| Editing | Only the author; **found:** someone muted, banned or no longer let in could still edit their old posts and comments. **Fixed:** they can't (`test_limits.py::test_someone_muted_or_banned_cant_edit_what_they_wrote`) |
| Changes | Every change needs the CSRF token (form field standalone, `X-CSRF-Token` behind the hub) |
| Staff API | API keys per account; owners-only settings; Studio Apps support's actions logged as Studio Apps |
| Sample people (demo) | A real sign-in with the same email takes over the sample profile and everything in it, once, by email; nobody else can |

## Embeds

- Only YouTube and Vimeo, recognised by address; the player address is built by Groups
  (`youtube-nocookie.com`, `player.vimeo.com` with `dnt=1`), never copied from the post.
- **Found:** a Vimeo `h=` value was copied from the link as typed (escaped, but not checked).
  **Fixed:** it must be hexadecimal, or it's dropped.
- Players load only when pressed; the title and picture were fetched once by the server, so readers
  don't contact YouTube or Vimeo until they press play.
- The page's Content-Security-Policy allows frames only from those two players.

## Link previews

- Read on the server, at most 1 MB, 5 seconds, 3 redirects, each checked.
- **Found:** the address was checked, then looked up again to connect, so a name could answer with
  a public address for the check and a private one for the call (DNS rebinding).
  **Fixed:** previews connect through `netguard.guarded_transport()`, which connects only to the
  address it has just checked (`test_limits.py::test_link_previews_cant_reach_the_servers_own_network`).
  Proxy settings from the environment are ignored for these calls.
- **Found:** a preview's picture, and pictures written in Markdown (`![](…)`), loaded straight from
  the other site, telling it who reads the group. **Fixed:** the preview's picture is fetched once
  and kept with the post (like a video's); Markdown pictures show as links
  (`test_limits.py::test_preview_pictures_and_markdown_pictures_never_load_from_elsewhere`).

## Limits

| Limit | Value |
| --- | --- |
| Post / comment | 10,000 / 4,000 characters |
| Pictures in a post | 10, each up to 10 MB and 60 megapixels; stored as WebP without camera details |
| File in a post | 1, up to 25 MB |
| A request to the community | **New:** the largest post plus 5 MB, refused before it's read (413), whether or not it says its size; forms with more files than a post can hold are refused |
| Groups per account | **New:** 100, or `GROUPS_MAX_GROUPS` |
| Posting, commenting, signing up | Per person and per IP address, per hour (unchanged) |

## Left as they are

- Pictures from the account's own R2 bucket are shown by redirect, so `img-src` allows `https:`.
  Nothing people post can name a picture address any more, so this only covers the business's
  own storage and its logo.
- Members' address (standalone) is set by the owner and may be on the local network, so it isn't
  run through the network guard.
