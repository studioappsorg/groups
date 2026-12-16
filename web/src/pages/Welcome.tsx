/**
 * Groups ·
 * web/src/pages/Welcome.tsx
 *
 * The first thing an owner sees after setting up: three steps to a working community.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import { api, type CommunitySettings, type Group } from '../api';
import { useTitle } from '../hooks';
import { Link } from '../router';
import { useHub } from '../session';
import { Loading, PageHeader, useLoad } from '../ui';

export function Welcome() {
  useTitle('Welcome');
  const hub = useHub();
  const [result] = useLoad(async () => {
    const [groups, community] = await Promise.all([
      api<{ data: Group[] }>('/groups'),
      api<CommunitySettings>('/settings/community'),
    ]);
    return { groups: groups.data, community };
  });
  return (
    <>
      <PageHeader title="Welcome to Groups" intro="A community for your business: public groups to welcome new people, private and course groups for the people you work with." />
      <Loading result={result}>{() => result.state === 'ready' && (
        <ol class="welcome-steps">
          <li class={result.data.groups.length ? 'is-done' : ''}>
            <h2>Make your first group</h2>
            <p>A public group is a good start: anyone can read it, and posting there signs people up.</p>
            <Link href="/groups" class="btn btn--primary">{result.data.groups.length ? 'See your groups' : 'Make a group'}</Link>
          </li>
          <li>
            <h2>Make it yours</h2>
            <p>Your colour, logo and contact email, and a newsletter box at sign-up if you want one.</p>
            <Link href="/settings?tab=community" class="btn">Community settings</Link>
          </li>
          {!hub && (
            <li>
              <h2>Set up email</h2>
              <p>So people get their sign-in links, replies and digests.</p>
              <Link href="/settings?tab=email" class="btn">Email settings</Link>
            </li>
          )}
          <li>
            <h2>Say hello</h2>
            <p>Open your community, sign up with your own email (you'll be a host of every group), and write the first post.</p>
            <a class="btn" href={result.data.community.url} target="_blank" rel="noopener">Open the community ↗</a>
          </li>
        </ol>
      )}</Loading>
    </>
  );
}
