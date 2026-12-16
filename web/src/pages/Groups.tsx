/**
 * Groups ·
 * web/src/pages/Groups.tsx
 *
 * The business's groups: the list, making one, and each group's settings in a box over the list
 * (design §4, §6.9). Posts, people and the moderation queue are in the community itself, where
 * staff are hosts of every group.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import { Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, changes, uploadForm, type Access, type Group, type HistoryItem, type MembersConnection, type Visibility } from '../api';
import { ask, FormBox } from '../box';
import { useTitle } from '../hooks';
import { Link, navigate } from '../router';
import { useHub, useIsOwner } from '../session';
import { Tabs } from '../tabs';
import { Button, Checkbox, count, describe, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useLoad, useSubmit } from '../ui';

const ACCESS: Array<[Access, string, string]> = [
  ['public', 'Public', 'Anyone can read it. People with an account post, and posting joins them.'],
  ['private', 'Private', 'Only members can read it. A host approves each person, or invites them.'],
  ['paid', 'Paid', 'For people with a course, membership or pack in Members, paid or free.'],
];

function accessWords(g: Pick<Group, 'access' | 'visibility'>): string {
  const kind = ACCESS.find(([key]) => key === g.access)?.[1] ?? g.access;
  return g.access === 'public' ? kind : `${kind} · ${g.visibility === 'hidden' ? 'Hidden' : 'Visible'}`;
}

export function GroupsPage() {
  useTitle('Groups');
  const [result, reload] = useLoad(() => api<{ data: Group[] }>('/groups'));
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader title="Groups" intro="Each group has its own feed, people and settings. Your community’s address is on each group."
                  actions={<Button variant="primary" onClick={() => setAdding(true)}>Make a group</Button>} />
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? (
          <EmptyState title="No groups yet">
            <p>Start with a public group to welcome people, or a private one for a course.</p>
            <Button variant="primary" onClick={() => setAdding(true)}>Make a group</Button>
          </EmptyState>
        ) : (
          <Pages items={result.data.data} row={58} head={34}>{(shown) => (
            <table class="table">
              <thead><tr><th>Group</th><th>Who can read it</th><th>People</th><th>Waiting</th><th>Address</th></tr></thead>
              <tbody>
                {shown.map((g) => (
                  <tr key={g.id} class="clickable" onClick={() => navigate(`/groups/${g.id}`)}>
                    <td><Link href={`/groups/${g.id}`}><strong>{g.name}</strong></Link>{g.description && <div class="muted small">{g.description}</div>}</td>
                    <td>{accessWords(g)}</td>
                    <td>{g.people}</td>
                    <td>{g.waiting ? <span class="pill">{g.waiting}</span> : <span class="muted">–</span>}</td>
                    <td><a href={g.url} target="_blank" rel="noopener" onClick={(e) => e.stopPropagation()}>Open ↗</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</Pages>
        )
      )}</Loading>
      {adding && <NewGroup onClose={() => setAdding(false)} onMade={(g) => { setAdding(false); reload(); navigate(`/groups/${g.id}`); }} />}
    </>
  );
}

function NewGroup({ onMade, onClose }: { onMade: (g: Group) => void; onClose: () => void }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [kind, setKind] = useState<'public' | 'private' | 'course'>('public');
  const { busy, error, onSubmit } = useSubmit(async () => {
    // Course groups start Paid + Hidden (design §4.2).
    const access: Access = kind === 'course' ? 'paid' : kind;
    const visibility: Visibility = kind === 'course' ? 'hidden' : 'visible';
    onMade(await api<Group>('/groups', 'POST', { name, description, access, visibility }));
    changes.dispatchEvent(new Event('change'));
  });
  return (
    <FormBox title="Make a group" action="Make group" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="Name" value={name} onValue={setName} required maxLength={80} placeholder="e.g. Morning Flow" />
      <Field label="One line about it" value={description} onValue={setDescription} maxLength={300} hint="Shows under its name and on its card." />
      <Select label="What kind of group?" value={kind} onValue={(v) => setKind(v as typeof kind)} options={[
        ['public', 'Public: anyone can read it, to welcome new people'],
        ['private', 'Private: members only, a host approves people'],
        ['course', 'For a course: hidden, open to people with the course'],
      ]} />
    </FormBox>
  );
}

// ---------------------------------------------------------------------------
// One group, in a box over the list

export function GroupPage({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Group>(`/groups/${id}`), [id]);
  return (
    <Loading result={result}>{() => result.state === 'ready' && <GroupTabs group={result.data} reload={reload} />}</Loading>
  );
}

function GroupTabs({ group, reload }: { group: Group; reload: () => void }) {
  useTitle(group.name);
  return (
    <>
      <PageHeader title={group.name} intro={group.in_words}
                  actions={<a class="btn" href={group.url} target="_blank" rel="noopener">Open the group ↗</a>} />
      {group.suspended && <Notice tone="error">Suspended: only your staff can see it. {group.suspended_why}</Notice>}
      {group.waiting > 0 && <Notice>{count(group.waiting, 'thing')} waiting for a host. <a href={`${group.url}/queue`} target="_blank" rel="noopener">Open the queue ↗</a></Notice>}
      <Tabs label={group.name} tabs={[
        ['settings', 'Who and how', () => <Basics group={group} onSaved={reload} />],
        ['about', 'About and rules', () => <About group={group} onSaved={reload} />],
        ['picture', 'Cover picture', () => <Cover group={group} onSaved={reload} />],
        ['history', 'History', () => <History group={group} />],
        ['suspend', group.suspended ? 'Suspended' : 'Suspend', () => <Suspend group={group} onSaved={reload} />],
        ['delete', 'Delete', () => <Delete group={group} />],
      ]} />
    </>
  );
}

function useSave(group: Group, onSaved: () => void) {
  const [saved, setSaved] = useState(false);
  const save = async (patch: Partial<Group>) => {
    await api<Group>(`/groups/${group.id}`, 'PATCH', patch);
    setSaved(true);
    onSaved();
    changes.dispatchEvent(new Event('change'));
  };
  return { saved, setSaved, save };
}

function Basics({ group, onSaved }: { group: Group; onSaved: () => void }) {
  const hub = useHub();
  const owner = useIsOwner();
  const [v, setV] = useState(group);
  const { saved, setSaved, save } = useSave(group, onSaved);
  const set = (patch: Partial<Group>) => { setV({ ...v, ...patch, ...(patch.access === 'public' ? { visibility: 'visible' } : {}) }); setSaved(false); };
  const [members] = useLoad(() => (owner && !hub ? api<MembersConnection>('/settings/members') : Promise.resolve(null)));
  const [productId, setProductId] = useState('');
  const [productName, setProductName] = useState('');
  const { busy, error, onSubmit } = useSubmit(() => save({
    name: v.name, slug: v.slug, access: v.access, visibility: v.visibility, who_can_post: v.who_can_post,
    who_can_comment: v.who_can_comment, join_mode: v.join_mode, hold_new_posts: v.hold_new_posts, hold_count: v.hold_count,
    adult_only: v.adult_only, default_notify: v.default_notify, course_url: v.course_url, products: v.products,
    ...(hub ? { bookings_types: v.bookings_types } : {}),
  }));
  const [classTypes] = useLoad(() => (hub ? api<{ data: Array<{ id: string; title: string }> }>('/groups/bookings-types') : Promise.resolve({ data: [] })));
  const toggleType = (id: string, on: boolean) => set({ bookings_types: on ? [...v.bookings_types, id] : v.bookings_types.filter((t) => t !== id) });
  const addProduct = () => {
    if (!productId.trim()) return;
    set({ products: [...v.products.filter((p) => p.id !== productId.trim()), { id: productId.trim(), name: productName.trim() }] });
    setProductId('');
    setProductName('');
  };
  const noMembers = !hub && members.state === 'ready' && members.data !== null && !members.data.configured;
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <div class="form-grid">
        <Field label="Name" value={v.name} onValue={(name) => set({ name })} required maxLength={80} />
        <Field label="Address" value={v.slug} onValue={(slug) => set({ slug: slug.toLowerCase() })} required maxLength={60}
               hint={`${group.url.replace(/[^/]+$/, '')}${v.slug}`} />
      </div>
      <fieldset class="choices">
        <legend>Who can read it and join</legend>
        {ACCESS.map(([key, label, about]) => (
          <label key={key} class="choice"><input type="radio" name="access" checked={v.access === key} onChange={() => set({ access: key })} />
            <span><strong>{label}</strong><br /><span class="muted small">{about}</span></span></label>
        ))}
      </fieldset>
      {v.access !== 'public' && (
        <Checkbox label="Hidden: only people in it can find it" checked={v.visibility === 'hidden'} onChecked={(h) => set({ visibility: h ? 'hidden' : 'visible' })}
                  hint="Hidden groups don't show in the list of groups, and their address says Not found to everyone else." />
      )}
      {v.access === 'public' && (
        <Select label="Joining" value={v.join_mode} onValue={(join_mode) => set({ join_mode: join_mode as Group['join_mode'] })} options={[
          ['open', 'Anyone with an account can join'], ['approval', 'A host approves each person'],
        ]} />
      )}
      {v.access === 'paid' && (
        <section class="subcard">
          <h3>Who gets in</h3>
          {noMembers && <Notice tone="error">Connect Members first, in <Link href="/settings?tab=members">Settings, Members</Link>, so Groups can check who has access.</Notice>}
          <p class="muted small">Anyone with one of these Members products, paid or free, gets in. Use the product's id from Members (prd_…).</p>
          {v.products.length ? (
            <ul class="plain-list">{v.products.map((p) => (
              <li key={p.id}><span><strong>{p.name || p.id}</strong> <code>{p.id}</code></span>
                <Button onClick={() => set({ products: v.products.filter((x) => x.id !== p.id) })}>Remove</Button></li>
            ))}</ul>
          ) : <p class="muted">No products yet: nobody can get in.</p>}
          <div class="form-grid">
            <Field label="Product id" value={productId} onValue={setProductId} placeholder="prd_…" />
            <Field label="Its name (for you)" value={productName} onValue={setProductName} />
          </div>
          <Button onClick={addProduct}>Add product</Button>
          <Field label="The course's address (Open course)" value={v.course_url} onValue={(course_url) => set({ course_url })} type="url"
                 placeholder="https://…/members/my/course/…" hint="Shows as Open course on the group, and Get access for people without it." />
        </section>
      )}
      <div class="form-grid">
        <Select label="Who can post" value={v.who_can_post} onValue={(x) => set({ who_can_post: x as Group['who_can_post'] })} options={[['members', 'Everyone in the group'], ['hosts', 'Hosts only (announcements)']]} />
        <Select label="Who can comment" value={v.who_can_comment} onValue={(x) => set({ who_can_comment: x as Group['who_can_comment'] })} options={[['members', 'Everyone in the group'], ['nobody', 'Nobody (comments off)']]} />
        <Select label="New members hear about" value={v.default_notify} onValue={(x) => set({ default_notify: x as Group['default_notify'] })}
                options={[['all', 'All posts'], ['highlights', 'Highlights: hosts’ posts and replies to them'], ['off', 'Nothing']]}
                hint="People who join by posting get Highlights." />
      </div>
      <Checkbox label="New members' first posts wait for a host" checked={v.hold_new_posts} onChecked={(hold_new_posts) => set({ hold_new_posts })}
                hint="Recommended for public groups. Hosts approve them in the group's Queue." />
      {v.hold_new_posts && <Select label="How many" value={String(v.hold_count)} onValue={(x) => set({ hold_count: Number(x) })}
                                   options={[1, 2, 3, 5].map((n): [string, string] => [String(n), `Their first ${n === 1 ? 'post or comment' : `${n} posts or comments`}`])} />}
      {hub && classTypes.state === 'ready' && classTypes.data.data.length > 0 && (
        <section class="subcard">
          <h3>Classes from Bookings</h3>
          <p class="muted small">Classes of these kinds show in the group's Events, with reminders. People still book them as usual.</p>
          {classTypes.data.data.map((t) => (
            <Checkbox key={t.id} label={t.title} checked={v.bookings_types.includes(t.id)} onChecked={(on) => toggleType(t.id, on)} />
          ))}
        </section>
      )}
      <Checkbox label="18+ only" checked={v.adult_only} onChecked={(adult_only) => set({ adult_only })} hint="People confirm they're 18 or over before taking part." />
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function About({ group, onSaved }: { group: Group; onSaved: () => void }) {
  const [description, setDescription] = useState(group.description);
  const [about, setAbout] = useState(group.about);
  const [rules, setRules] = useState(group.rules.join('\n'));
  const { saved, setSaved, save } = useSave(group, onSaved);
  const { busy, error, onSubmit } = useSubmit(() => save({
    description, about, rules: rules.split('\n').map((r) => r.trim()).filter(Boolean),
  }));
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Field label="One line about it" value={description} onValue={(x) => { setDescription(x); setSaved(false); }} maxLength={300} />
      <TextArea label="About the group" rows={8} value={about} onValue={(x) => { setAbout(x); setSaved(false); }} hint="On its About tab. Markdown works: **bold**, lists, links." />
      <TextArea label="Rules, one per line" rows={6} value={rules} onValue={(x) => { setRules(x); setSaved(false); }} hint="Shown beside the feed and on the About tab, numbered." />
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function Cover({ group, onSaved }: { group: Group; onSaved: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const upload = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    setBusy(true);
    const form = new FormData();
    form.append('file', file);
    try {
      await uploadForm(`/groups/${group.id}/cover`, form, 'PUT');
      onSaved();
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (await ask('Take the cover picture away?', 'Take it away')) api(`/groups/${group.id}/cover`, 'DELETE').then(onSaved, (e) => setError(describe(e)));
  };
  return (
    <section class="card form-card">
      {error && <Notice tone="error">{error}</Notice>}
      {group.cover ? <img class="cover-preview" src={group.cover} alt="" /> : <p class="muted">No cover picture yet. A wide picture works best, about 1600 by 400.</p>}
      <label class="btn">{busy ? 'Uploading…' : group.cover ? 'Choose another picture' : 'Choose a picture'}
        <input type="file" accept="image/*" hidden onChange={(e) => void upload((e.currentTarget as HTMLInputElement).files?.[0])} /></label>
      {group.cover && <Button onClick={() => void remove()}>Take it away</Button>}
    </section>
  );
}

function History({ group }: { group: Group }) {
  const [result] = useLoad(() => api<{ data: HistoryItem[] }>(`/groups/${group.id}/history`), [group.id]);
  return (
    <section class="card">
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length ? (
          <ul class="plain-list">{result.data.data.map((h) => (
            <li key={h.id}><span><strong>{h.user_name}</strong> {h.action}{Object.keys(h.changes).length ? `: ${Object.keys(h.changes).map((k) => k.replace(/_/g, ' ')).join(', ')}` : ''}</span><span class="muted small">{formatDate(h.at)}</span></li>
          ))}</ul>
        ) : <p class="muted">No changes yet.</p>
      )}</Loading>
    </section>
  );
}

function Suspend({ group, onSaved }: { group: Group; onSaved: () => void }) {
  const [why, setWhy] = useState('');
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    try {
      if (group.suspended) await api(`/groups/${group.id}/restore`, 'POST');
      else await api(`/groups/${group.id}/suspend`, 'POST', { why });
      changes.dispatchEvent(new Event('change'));
      onSaved();
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <section class="card form-card">
      {error && <Notice tone="error">{error}</Notice>}
      {group.suspended ? (
        <>
          <p>It's suspended: {group.suspended_why}. People in it see Not found until you bring it back. Nothing in it is deleted.</p>
          <div><Button onClick={() => void go()}>Bring it back</Button></div>
        </>
      ) : (
        <>
          <p>Suspending a group hides it from everyone but your staff while you sort something out. Nothing in it is deleted.</p>
          <TextArea label="Why" rows={2} value={why} onValue={setWhy} hint="In its moderation log, and shown to your staff." />
          <div><Button variant="danger" disabled={!why.trim()} onClick={() => void go()}>Suspend it</Button></div>
        </>
      )}
    </section>
  );
}

function Delete({ group }: { group: Group }) {
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    if (!(await ask(`Delete ${group.name}?`, 'Delete it', 'Its address stops working now. Its posts are kept for 30 days in case it was a mistake, then deleted.'))) return;
    try {
      await api(`/groups/${group.id}`, 'DELETE');
      changes.dispatchEvent(new Event('change'));
      navigate('/groups');
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <section class="card form-card">
      {error && <Notice tone="error">{error}</Notice>}
      <p>Deleting a group takes it away for everyone in it.</p>
      <div><Button variant="danger" onClick={() => void go()}>Delete this group</Button></div>
    </section>
  );
}
