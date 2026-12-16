/**
 * Groups ·
 * web/src/pages/SettingsCommunity.tsx
 *
 * Settings: how the community looks to customers, the connection to Members for paid groups,
 * and words that send a post to the moderation queue.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import { useState } from 'preact/hooks';
import { api, type CommunitySettings, type MembersConnection } from '../api';
import { Button, CopyText, describe, Field, Loading, Notice, TextArea, useLoad, useSubmit } from '../ui';

export function CommunityCard() {
  const [result] = useLoad(() => api<CommunitySettings>('/settings/community'));
  return <Loading result={result}>{() => result.state === 'ready' && <CommunityForm initial={result.data} />}</Loading>;
}

function CommunityForm({ initial }: { initial: CommunitySettings }) {
  const [v, setV] = useState(initial);
  const [saved, setSaved] = useState(false);
  const set = (patch: Partial<CommunitySettings>) => { setV({ ...v, ...patch }); setSaved(false); };
  const { busy, error, onSubmit } = useSubmit(async () => {
    const { url: _url, ...body } = v;
    setV({ ...(await api<CommunitySettings>('/settings/community', 'PUT', body)), url: v.url });
    setSaved(true);
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Community</h2>
      <p class="muted small">Your groups are at <CopyText text={v.url} /></p>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <div class="form-grid">
        <label class="field"><span>Colour</span><input type="color" value={v.accent} onInput={(e) => set({ accent: e.currentTarget.value })} /></label>
        <Field label="Logo address" type="url" value={v.logo_url} onValue={(logo_url) => set({ logo_url })} placeholder="https://…" hint="A picture on your website, at most 40 pixels high is shown." />
        <Field label="Contact email" type="email" value={v.support_email} onValue={(support_email) => set({ support_email })} hint="Contact us, at the bottom of every page." />
        <Field label="Your own terms (address)" type="url" value={v.terms_url} onValue={(terms_url) => set({ terms_url })} hint="Empty: Groups' plain terms and rules page." />
      </div>
      <Field label="Newsletter sign-up wording" value={v.newsletter} onValue={(newsletter) => set({ newsletter })} maxLength={200}
             placeholder="Send me the monthly newsletter" hint="Empty: no newsletter box at sign-up. When ticked, the time is kept as their consent." />
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

export function MembersCard() {
  const [result, reload] = useLoad(() => api<MembersConnection>('/settings/members'));
  return <Loading result={result}>{() => result.state === 'ready' && <MembersForm initial={result.data} onSaved={reload} />}</Loading>;
}

function MembersForm({ initial, onSaved }: { initial: MembersConnection; onSaved: () => void }) {
  const [url, setUrl] = useState(initial.url);
  const [key, setKey] = useState('');
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/settings/members', 'PUT', { url, ...(key ? { api_key: key } : {}) });
    setKey('');
    setMessage({ tone: 'success', text: 'Saved.' });
    onSaved();
  });
  const test = () => {
    setMessage(null);
    api<{ ok: boolean; message: string }>('/settings/members/test', 'POST')
      .then((r) => setMessage({ tone: r.ok ? 'success' : 'error', text: r.message }), (e) => setMessage({ tone: 'error', text: describe(e) }));
  };
  if (initial.hub) {
    return (
      <section class="card form-card">
        <h2>Members</h2>
        <p>StudioHub connects Groups and Members: paid groups check with Members by themselves. There's nothing to set up here.</p>
      </section>
    );
  }
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Members</h2>
      <p class="muted small">Paid groups open to people with a course, membership or pack in Members. Groups asks Members who has one, with an API key from Members (Settings, API keys there, read only).</p>
      {error && <Notice tone="error">{error}</Notice>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      <Field label="Members' address" type="url" value={url} onValue={setUrl} placeholder="https://studio.example.com/members" />
      <Field label="API key" type="password" value={key} onValue={setKey} autoComplete="off" hint={initial.key_set ? 'Saved. Paste a new one to change it.' : 'Starts mb_'} />
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button><Button onClick={test}>Test</Button></div>
    </form>
  );
}

export function WordsCard() {
  const [result] = useLoad(() => api<{ words: string[] }>('/settings/blocked-words'));
  return <Loading result={result}>{() => result.state === 'ready' && <WordsForm initial={result.data.words} />}</Loading>;
}

function WordsForm({ initial }: { initial: string[] }) {
  const [text, setText] = useState(initial.join('\n'));
  const [saved, setSaved] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    const r = await api<{ words: string[] }>('/settings/blocked-words', 'PUT', { words: text.split('\n') });
    setText(r.words.join('\n'));
    setSaved(true);
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Blocked words</h2>
      <p class="muted small">A post or comment with one of these waits in its group's Queue for a host. Whole words and phrases, any capitals.</p>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <TextArea label="One word or phrase per line" rows={10} value={text} onValue={(x) => { setText(x); setSaved(false); }} />
      <p class="muted small">Each group's hosts approve new members' first posts, deal with reports, and mute or ban people, in the group's Queue and People tabs.</p>
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}
