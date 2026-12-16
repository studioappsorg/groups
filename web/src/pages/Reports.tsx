/**
 * Groups ·
 * web/src/pages/Reports.tsx
 *
 * What people have reported, across every group, with the thread it's in (design §8, §10).
 * Hosts can also deal with reports in the community's queue; this is the staff's one place,
 * and where Studio Apps support, let in by the owner, sees what was escalated to it.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import { useState } from 'preact/hooks';
import { api, changes, type Report } from '../api';
import { useTitle } from '../hooks';
import { Button, Checkbox, describe, EmptyState, formatDate, Loading, Notice, PageHeader, useLoad } from '../ui';

export function ReportsPage() {
  useTitle('Reports');
  const [all, setAll] = useState(false);
  const [escalated, setEscalated] = useState(false);
  const [result, reload] = useLoad(
    () => api<{ data: Report[] }>(`/reports?status=${all ? 'all' : 'open'}${escalated ? '&escalated=true' : ''}`),
    [all, escalated],
  );
  return (
    <>
      <PageHeader title="Reports" intro="Posts and comments people reported. Removing one takes it down and says so in the group's moderation log." />
      <div class="toolbar">
        <Checkbox label="Dealt with too" checked={all} onChecked={setAll} />
        <Checkbox label="Only those told to Studio Apps" checked={escalated} onChecked={setEscalated} />
      </div>
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length
          ? result.data.data.map((r) => <ReportCard key={r.id} report={r} onDone={reload} />)
          : <EmptyState title="Nothing reported">When someone reports a post or comment, it's here.</EmptyState>
      )}</Loading>
    </>
  );
}

function ReportCard({ report, onDone }: { report: Report; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const decide = async (action: 'remove' | 'dismiss') => {
    try {
      await api(`/reports/${report.id}`, 'POST', { action });
      changes.dispatchEvent(new Event('change'));
      onDone();
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <section class="card report">
      {error && <Notice tone="error">{error}</Notice>}
      <p class="muted small">
        {report.group?.name ?? 'A deleted group'} · {report.reason} · reported by {report.reporter} · {formatDate(report.created_at)}
        {report.escalated && <strong> · Told Studio Apps</strong>}
      </p>
      {report.note && <p>“{report.note}”</p>}
      {report.item ? (
        <blockquote><strong>{report.item.author}</strong> ({report.target_type}{report.item.status === 'removed' ? ', removed' : ''}): {report.item.body}</blockquote>
      ) : <p class="muted">It's gone.</p>}
      {report.post && (
        <details>
          <summary>The thread</summary>
          <p><strong>{report.post.author}</strong>: {report.post.body} {report.post.url && <a href={report.post.url} target="_blank" rel="noopener">Open ↗</a>}</p>
          <ul class="plain-list">{report.thread.map((c) => (
            <li key={c.id}><span><strong>{c.author}</strong>: {c.body}{c.status !== 'published' ? ` (${c.status})` : ''}</span></li>
          ))}</ul>
        </details>
      )}
      {report.status === 'open' ? (
        <div class="actions">
          <Button variant="danger" onClick={() => void decide('remove')}>Remove it</Button>
          <Button onClick={() => void decide('dismiss')}>It's fine</Button>
        </div>
      ) : <p class="muted small">{report.status === 'removed' ? 'Removed' : 'Dismissed'} {report.resolved_at ? formatDate(report.resolved_at) : ''}</p>}
    </section>
  );
}
