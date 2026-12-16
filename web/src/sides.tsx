/**
 * The panels beside every screen. Left: what to do next, and what's coming up. Right: how to do
 * what this screen is for, in a few short steps, with the exact words on the buttons.
 */

import type { PanelContent } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, changes, type Group } from './api';
import { Link } from './router';
import { useHub, useSession } from './session';

// ---------------------------------------------------------------------------
// Left: what to do next

export function useNextSteps(address: string): PanelContent {
  const { session } = useSession();
  const account = session.account?.id;
  const [groups, setGroups] = useState<Group[] | null>(null);
  useEffect(() => {
    if (!account) return;
    let current = true;
    let soon: ReturnType<typeof setTimeout>;
    const read = () => void api<{ data: Group[] }>('/groups').then((d) => current && setGroups(d.data)).catch(() => undefined);
    const changed = () => { clearTimeout(soon); soon = setTimeout(read, 500); };
    read();
    changes.addEventListener('change', changed);
    return () => {
      current = false;
      clearTimeout(soon);
      changes.removeEventListener('change', changed);
    };
  }, [address, account]);
  const waiting = (groups ?? []).filter((g) => g.waiting > 0);
  return { title: 'What to do next', count: waiting.length, body: groups && <NextSteps groups={groups} /> };
}

function Next({ href, title, detail, now, outside }: { href: string; title: string; detail: string; now?: boolean; outside?: boolean }) {
  return (
    <li class={`next${now ? ' next--now' : ''}`}>
      {outside
        ? <a href={href} target="_blank" rel="noopener" class="next__link"><strong>{title}</strong>{detail && <span>{detail}</span>}</a>
        : <Link href={href} class="next__link"><strong>{title}</strong>{detail && <span>{detail}</span>}</Link>}
    </li>
  );
}

function NextSteps({ groups }: { groups: Group[] }) {
  const waiting = groups.filter((g) => g.waiting > 0);
  const people = groups.reduce((n, g) => n + g.people, 0);
  return (
    <>
      <ul class="next-list">
        {waiting.map((g) => <Next key={g.id} now outside href={`${g.url}/queue`} title={`${g.waiting} waiting in ${g.name}`} detail="Posts, reports or people to approve" />)}
        {!groups.length && <Next href="/welcome" title="Make your first group" detail="A few quick steps" />}
        {groups.length > 0 && !waiting.length && <li class="muted">Nothing waiting. You’re up to date.</li>}
      </ul>
      <dl class="side-figures">
        <div><dt>Groups</dt><dd>{groups.length}</dd></div>
        <div><dt>People in them</dt><dd>{people.toLocaleString()}</dd></div>
      </dl>
    </>
  );
}

// ---------------------------------------------------------------------------
// Right: how to

interface Help { steps?: string[]; good?: string[] }

/** Most specific first: the first that matches is used. `alone`: only where Groups isn't behind StudioHub. */
const HELP: Array<[screen: RegExp, help: Help, alone?: true]> = [
  [/^\/groups\/.+tab=about/, { steps: ['Write a line about the group, and more for its About tab.', 'Add its rules, one per line.', 'Press Save.'], good: ['Rules show beside the feed, numbered.'] }],
  [/^\/groups\/.+tab=picture/, { steps: ['Press Choose a picture.'], good: ['Wide pictures work best: about 1600 by 400.'] }],
  [/^\/groups\/.+tab=history/, { good: ['Every change to the group’s settings, and who made it.'] }],
  [/^\/groups\/.+tab=delete/, { good: ['Its posts are kept for 30 days in case it was a mistake.'] }],
  [/^\/groups\/.+/, {
    steps: ['Choose who can read it and join.', 'Choose who can post and comment.', 'Press Save.'],
    good: ['Hidden groups say Not found to everyone outside them.', 'Posts, people and the Queue are in the group itself: press Open the group.'],
  }],
  [/^\/groups/, {
    steps: ['Press Make a group.', 'Choose public, private, or for a course.', 'Open it and write the first post.'],
    good: ['You’re a host of every group when you sign in to the community with your own email.'],
  }],
  [/^\/settings\?tab=community/, { steps: ['Choose your colour and logo.', 'Add a contact email.', 'Press Save.'], good: ['This is what your community sees.'] }],
  [/^\/settings\?tab=members/, { steps: ['In Members, make an API key that can read.', 'Paste Members’ address and the key here.', 'Press Save, then Test.'], good: ['Paid groups need this on an install of their own.'] }],
  [/^\/settings\?tab=moderation/, { good: ['Posts with these words wait for a host.', 'Each group’s hosts deal with them in its Queue.'] }],
  [/^\/settings\?tab=email/, { steps: ['Fill in the details from your email provider.', 'Press Save.', 'Press Send a test.'], good: ['You only do this once.'] }],
  [/^\/settings\?tab=files/, { good: ['Most people can leave this alone.', 'With lots of pictures, Cloudflare R2 is better.'] }],
  [/^\/settings\?tab=keys/, { good: ['Most people never need this page.', 'It’s for connecting other programs.'] }],
  [/^\/settings\?tab=backups/, { steps: ['Press Download a backup.', 'Keep the file somewhere safe.'], good: ['It holds everything in this account.', 'Restoring one replaces what’s here now.'] }],
  [/^\/settings/, { steps: ['Put in your business name.', 'Choose your time zone.', 'Press Save.'] }, true],
  [/^\/settings/, { good: ['What StudioHub looks after is changed there, once for every app.'] }],
  [/^\/users/, { steps: ['Press Add someone.', 'Put in their name, email and a first password.', 'Tell them the password.'], good: ['These are the people who work here, not your community.'] }, true],
  [/^\/users/, { good: ['Add people and change what they can do in StudioHub.'] }],
  [/^\/help/, { good: ['Click a question to see its answer.'] }],
  [/^\/welcome/, { good: ['Do these in order. It takes a few minutes.', 'You can change everything later.'] }],
  [/^\/accounts/, { good: ['Each business here is kept completely apart.'] }],
  [/^\/account/, { good: ['Changing your password logs you out everywhere else.'] }],
];

export function useHelp(address: string): PanelContent {
  const hub = useHub();
  const help = HELP.find(([screen, , alone]) => screen.test(address) && !(alone && hub))?.[1] ?? { good: ['Choose a section at the top.'] };
  return {
    title: 'How to',
    body: (
      <div class="howto">
        {help.steps && <ol class="howto__steps">{help.steps.map((s) => <li key={s}>{s}</li>)}</ol>}
        {help.steps && help.good && <h3 class="side-title">Good to know</h3>}
        {help.good && <ul class="howto__good">{help.good.map((g) => <li key={g}>{g}</li>)}</ul>}
        {address !== '/help' && <p class="howto__more"><Link href="/help">More answers</Link></p>}
      </div>
    ),
  };
}
