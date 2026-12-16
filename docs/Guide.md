# Setting up Groups

## First steps

1. **Groups > Make a group.** Start with a public group to welcome people, or a private one for a course.
2. **Settings > Community.** Your colour, logo and contact email, and a newsletter box at sign-up if you want one.
3. **Settings > Email.** People sign in with emailed links, so nothing works for them until email does. Behind StudioHub, the hub's email is used.
4. Open your community (the address is on each group, and in Settings > Community), **sign up with the same email you use here**, and write the first post. With that email you're a host of every group.

## Kinds of group

| | Who can read it | Who can post | How people join |
|---|---|---|---|
| **Public** | Anyone, even without an account | People with an account | Join, or just post or reply: that joins them |
| **Private** | Members only | Members | Request to join (a host approves), or an invitation by email |
| **Paid** | Members only | Members | Having one of the group's Members products, paid or free |

Private and paid groups can be **hidden**: they aren't listed or searchable, and their address says Not found to anyone outside. Course groups start Paid and Hidden.

## Paid groups and Members

1. In Members, **Settings > API keys**: make a key that can only read.
2. In Groups, **Settings > Members**: paste Members' address and the key. Press Test.
3. On the group, **Who and how**: choose Paid, add the Members products that open it (their ids, `prd_…`), and paste the course's address for the Open course button.

Behind StudioHub there's nothing to set up: the hub asks Members for Groups.

Groups asks Members the first time someone opens the group, trusts the answer for 10 minutes, and asks again for everyone each night. Someone whose access has ended shows as **Deleted account** on their posts until it comes back.

## Looking after a group

You do this in the community itself, as a host:

- **Queue** (beside the group's tabs): new members' first posts if the group holds them, posts with a blocked word, reports and join requests. Approve, remove, dismiss, mute for 7 days, or ban.
- **People:** make someone a host or moderator (a teaching assistant, say), mute, remove or ban.
- **Pin** a post from its ⋯ menu. **Events:** add a session, with an online link only members see.
- **Settings > Moderation** here: words that send a post to the queue, in every group.
- **Reports** (in this app): everything reported across all your groups, with the thread it's in.
- **Suspend** (a group's *Suspend* tab): hides the group from everyone but your staff while you sort something out. Nothing is deleted; *Bring it back* undoes it.

On the hosted service, someone reporting something serious can tick *Tell Studio Apps too*. Studio Apps support only looks if you let them in (StudioHub > People); anything they remove or suspend shows as Studio Apps in the group's moderation log.

Removed posts are kept for 30 days in case it was a mistake, then deleted.

## Pictures and files

Kept on this server, or on Cloudflare R2 (**Settings > Files**): with lots of pictures R2 is better, as its downloads are free. Pictures are resized and their camera details removed. Videos aren't uploaded: people paste YouTube or Vimeo links, which show as players that load only when pressed. Vimeo videos limited to your own domain work.

## For the law (Australia first)

People confirm they're 16 or over when they sign up (18 for an 18+ group) and accept the terms. Every post can be reported. Each person can download their data and delete their account from their account page. Before running public groups for real, check the current eSafety guidance; see the design doc §10.
