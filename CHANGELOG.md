# Changelog

## 1.2.0

- **Fits the screen it's on**, as AstrologyStudio does: Groups scales itself to the window, a
  little smaller on a small laptop (down to 80%) and larger on a big screen (up to 140%), so a
  screen shows in full with nothing cut off and no empty space around it. It follows the window as
  you resize it. Phones keep their own size, and printing is always at 100%.
- **Text size**, in StudioHub's Appearance: Fit to screen (the standard), or a set 90%, 100%, 115%
  or 130%, for that device. Groups follows it.
- Uses @studioapps/ui 0.7.0.

## 1.1.0

- **Each person's own look.** On their Account page, under **How it looks**: light, dark or match
  my device; a light and a dark background (Linen, White or Mist; Navy, Charcoal or Black); and a
  colour: the business's own, one of twelve, or their own pick. Each choice shows and saves straight
  away. It's the same control and colour sums as StudioHub's Appearance, so buttons, links and
  highlights stay readable (WCAG AA) on every background.
- The look is kept on their record and in their browser: it follows them to other devices, and to
  **Members** on the same address (Members 0.14.0 or later). The newest choice wins.
- People who never choose see Groups as before, in the business's colour.

## 1.0.1

- Reply and edit boxes under comments stay closed until you press Reply or Edit (they were all open).
- The Queue button's shield icon is the right size, so the button no longer wraps.

## 1.0.0

- **First full release.** Everything in the plan (0.1 to 1.0) is in. Groups is in StudioHub's
  catalog (needs StudioHub 0.18.0), and the Demo module (0.2.8) fills it with Swan River Yoga's
  Studio News and Members' Circle. No changes to Groups itself since 0.5.0.

## 0.5.0

- **The demo:** Groups loads the Demo module's sample yoga studio (StudioHub's demo accounts): a public
  Studio News group, the Members' Circle opened by its class packs, posts, replies, likes and
  events. Sample people who later sign in for real keep what's theirs. Format: `docs/Demo-format.md`.
- **Security review** (`docs/Security-Review.md`). Link-preview pictures are kept with the post and
  pictures in Markdown show as links, so nothing in a group loads from another site; link previews
  can't be pointed at the server's own network by a name that changes its answer; people who are
  muted, banned or no longer let in can't edit what they wrote; Vimeo links are checked more closely.
- **Limits:** a request to the community can't be bigger than the largest post; up to 100 groups per
  account (`GROUPS_MAX_GROUPS`).
- Someone whose customer id changes (an install moving into StudioHub) keeps their memberships,
  posts and likes.

## 0.4.0

- **Reports** in the staff app: everything reported across your groups, with the thread it's in.
  Remove it or say it's fine; either way it's in the group's moderation log.
- **Suspend a group** (its *Suspend* tab): it's Not found to everyone but your staff until you
  bring it back. Nothing in it is deleted.
- **Hosted:** *Tell Studio Apps too* on a report emails Studio Apps support (`GROUPS_SUPPORT_EMAIL`).
  When the owner lets support in from StudioHub, what support removes or suspends is logged as
  Studio Apps, and only support can bring back a group it suspended.

## 0.3.0

- **Link a lesson** (behind StudioHub). In a course group, the composer has *Link a lesson*: choose
  one of the course's lessons from Members, and the post shows a card that opens it in the member
  area. Members decides who may open it. Needs Members 0.13.0, which also tells members their
  course has a group: on the buy page, in their email, on their home page and in every lesson.

## 0.2.0

- **A group's classes from Bookings** (behind StudioHub). In a group's *Who and how*, tick the kinds
  of class to show. Their classes appear in the group's Events tab and Next live session banner,
  with reminders, move when Bookings moves them and show as cancelled when they're cancelled.
  People still book them as usual. Needs Bookings 0.30.0.

## 0.1.0 — 16 Dec 2026

The first release, built through the iteration plan (docs/Groups-iterations.md). What each step
brought, and what's still to come, is in docs/Build-Status.md. Released for testing, ahead of step 1.0.
