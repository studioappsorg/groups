/**
 * Groups ·
 * web/src/pages/Help.tsx
 *
 * Short answers to the common questions, one click from anywhere.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import type { ComponentChildren } from 'preact';
import { Link } from '../router';
import { useHub } from '../session';
import { PageHeader } from '../ui';

function questions(hub: boolean): Array<[string, ComponentChildren]> {
  return [
    ['What’s the difference between public, private and paid?', <>Anyone can read a <b>public</b> group, and people with an account post there (posting joins them). Only members read a <b>private</b> group: a host approves each person, or invites them. A <b>paid</b> group is for people with a course, membership or pack in Members, paid or free.</>],
    ['What does Hidden do?', <>A hidden group isn’t in the list of groups, isn’t searchable, and its address says Not found to everyone outside it, so it doesn’t give away that it exists. Course groups start Paid and Hidden.</>],
    ['How do I post as a host?', <>Open your community and sign up with the same email you use here. You’re a host of every group: your posts get a Host badge, and you can pin, approve and remove.</>],
    ['How do people join?', <>Public groups: the Join button, or just writing a post or reply. Private: Request to join (a host approves), or an invitation by email. Paid: having the course or membership in Members.</>],
    ['Where do I approve posts and deal with reports?', <>In each group’s Queue tab, in the community. New members’ first posts wait there if the group holds them, and so does anything with a <Link href="/settings?tab=moderation">blocked word</Link>.</>],
    ['How do paid groups know who has access?', hub
      ? <>StudioHub asks Members for Groups, so there’s nothing to set up. Pick the Members products on the group’s Who and how tab.</>
      : <>Connect Members in <Link href="/settings?tab=members">Settings, Members</Link>, then pick the Members products on the group’s Who and how tab. Groups checks again every night, and anyone whose access has ended shows as Deleted account.</>],
    ['Can I embed videos?', <>Paste a YouTube or Vimeo link into a post. It shows as a player that only loads when someone presses play. Video files can’t be uploaded.</>],
    ['Why didn’t an email arrive?', hub
      ? <>Email is set up in StudioHub.</>
      : <>Check <Link href="/settings?tab=email">Settings, Email</Link> and send a test.</>],
    ['Where is my data?', <>On your server. Download a copy any time from <Link href="/settings?tab=backups">Settings, Backups</Link>. Each person can download their own data, or delete their account, from their account page.</>],
  ];
}

export function Help() {
  const hub = useHub();
  return (
    <>
      <PageHeader title="Help" intro="Quick answers. Click a question." />
      <div class="help">
        {questions(hub).map(([q, a]) => (
          <details class="card" key={q} name="help">
            <summary><strong>{q}</strong></summary>
            <p class="help-answer">{a}</p>
          </details>
        ))}
        <p class="muted small">Getting started again: <Link href="/welcome">the first steps</Link>.</p>
      </div>
    </>
  );
}
