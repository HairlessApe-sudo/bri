'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { CATEGORY_LABELS, STATUS_LABELS, call, formatWhen, unitTree, type Unit } from '@/lib/workspace-client';

type Summary = { record_id: string; title: string; category: string; scope_node_id: string; scope_name: string; status: string;
  source_kind: string; excerpt: string; updated_at: string; mine: boolean };
type Listing = { records: Summary[]; units: Unit[]; permissions: Record<string, string[]> };
type Detail = { record_id: string; title: string; body: string; category: string; scope_node_id: string; scope_name: string; status: string;
  version: number; published_version: number | null; source: { kind: string; file_name: string | null; media_type: string | null; sha256: string };
  owner_is_me: boolean; created_at: string; updated_at: string;
  history: { action: string; version: number; by_me: boolean; comment: string | null; at: string }[];
  versions: { version: number; title: string; source_kind: string; file_name: string | null; at: string }[]; actions: string[] };
type Notice = { tone: 'success' | 'error'; text: string } | null;

const ACTION_LABELS: Record<string, string> = { submit: 'Submit for review', approve: 'Approve', reject: 'Request changes', publish: 'Publish',
  withdraw: 'Withdraw', archive: 'Archive', restore: 'Restore as draft' };
const HISTORY_LABELS: Record<string, string> = { created: 'Created', edited: 'Edited (new version)', submitted: 'Submitted for review', approved: 'Approved',
  rejected: 'Changes requested', published: 'Published', withdrawn: 'Withdrawn', archived: 'Archived', restored: 'Restored as draft' };

function Status({ status }: { status: string }) {
  const s = STATUS_LABELS[status] ?? { label: status, tone: 'neutral' };
  return <span className={`ws-pill tone-${s.tone}`} data-status={status}>{s.label}</span>;
}

function NoticeLine({ notice }: { notice: Notice }) {
  return notice ? <p className={`ws-notice ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p> : null;
}

export function KnowledgeLibrary() {
  const [filters, setFilters] = useState({ q: '', category: '', scope: '', status: '' });
  const [applied, setApplied] = useState(filters);
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<'none' | 'write' | 'upload'>('none');
  const load = useCallback(async (values: typeof filters) => {
    const query = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
    const result = await call<Listing>(`library${query.size ? `?${query}` : ''}`);
    if (result.ok && result.data) { setListing(result.data); setError(null); } else setError(result.detail);
  }, []);
  useEffect(() => { void load(applied); }, [applied, load]);
  const tree = useMemo(() => unitTree(listing?.units ?? []), [listing]);
  const contributeUnits = useMemo(() => tree.filter(u => listing?.permissions['knowledge:propose']?.includes(u.node_id)), [tree, listing]);
  const filtered = Object.values(applied).some(Boolean);

  return <div className="ws-page">
    <section className="ws-panel" aria-labelledby="find-title">
      <div className="ws-panel-head"><h2 id="find-title">Find knowledge</h2>
        {contributeUnits.length > 0 && <div className="ws-actions">
          <button className="ws-button small" type="button" onClick={() => setMode(mode === 'write' ? 'none' : 'write')}>New knowledge</button>
          <button className="ws-button secondary small" type="button" onClick={() => setMode(mode === 'upload' ? 'none' : 'upload')}>Upload document</button></div>}
      </div>
      <form className="ws-form ws-grid-4" role="search" onSubmit={e => { e.preventDefault(); setApplied(filters); }}>
        <label>Search<input type="search" value={filters.q} maxLength={200} placeholder="Words in the title or text" onChange={e => setFilters({ ...filters, q: e.target.value })} /></label>
        <label>Category<select value={filters.category} onChange={e => setFilters({ ...filters, category: e.target.value })}><option value="">All categories</option>
          {Object.entries(CATEGORY_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label>Department or team<select value={filters.scope} onChange={e => setFilters({ ...filters, scope: e.target.value })}><option value="">Whole organisation</option>
          {tree.map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>
        <label>Status<select value={filters.status} onChange={e => setFilters({ ...filters, status: e.target.value })}><option value="">Any status</option>
          {Object.entries(STATUS_LABELS).map(([v, s]) => <option key={v} value={v}>{s.label}</option>)}</select></label>
        <div className="ws-actions"><button className="ws-button" type="submit">Search</button>
          {filtered && <button className="ws-button secondary" type="button" onClick={() => { const empty = { q: '', category: '', scope: '', status: '' }; setFilters(empty); setApplied(empty); }}>Clear</button>}</div>
      </form>
    </section>
    {mode !== 'none' && <EditorPanel mode={mode} units={contributeUnits} onClose={() => setMode('none')} />}
    {error && <p className="ws-notice error" role="alert">{error}</p>}
    {!listing && !error && <p className="ws-muted" role="status">Loading…</p>}
    {listing && <section className="ws-panel" aria-labelledby="records-title">
      <div className="ws-panel-head"><h2 id="records-title">Knowledge</h2><span className="ws-count">{listing.records.length}</span></div>
      {listing.records.length === 0
        ? <p className="ws-empty">{filtered ? 'No knowledge matches these filters.' : contributeUnits.length ? 'Your library is empty. Add the first record with New knowledge or Upload document.' : 'No published knowledge is available to you yet.'}</p>
        : <ul className="ws-records">{listing.records.map(r => <li key={r.record_id} data-record={r.title}>
          <div className="ws-record-head"><Link href={`/library/${r.record_id}`} className="ws-record-title">{r.title}</Link><Status status={r.status} /></div>
          <p className="ws-record-meta">{CATEGORY_LABELS[r.category] ?? r.category} · {r.scope_name || 'Organisation'} · {r.source_kind === 'document' ? 'From a document' : 'Written in BRI'} · Updated {formatWhen(r.updated_at)}{r.mine ? ' · Yours' : ''}</p>
          <p className="ws-record-excerpt">{r.excerpt}</p></li>)}</ul>}
    </section>}
  </div>;
}

function EditorPanel({ mode, units, onClose, record }: { mode: 'write' | 'upload' | 'edit'; units: (Unit & { depth?: number })[]; onClose: () => void; record?: Detail }) {
  const router = useRouter();
  const [title, setTitle] = useState(record?.title ?? '');
  const [body, setBody] = useState(record?.body ?? '');
  const [category, setCategory] = useState(record?.category ?? 'guidance');
  const [scope, setScope] = useState(record?.scope_node_id ?? units[0]?.node_id ?? '');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    setNotice(null);
    if (!scope) { setNotice({ tone: 'error', text: 'Choose the department or team this knowledge belongs to.' }); return; }
    let result;
    setBusy(true);
    try {
      if (mode === 'upload') {
        if (!file) { setNotice({ tone: 'error', text: 'Choose a file to upload.' }); return; }
        if (!/\.(txt|md|docx|pdf)$/i.test(file.name)) { setNotice({ tone: 'error', text: 'This file type is not supported. Upload a .txt, .md, .docx or .pdf file.' }); return; }
        if (file.size > 5 * 1024 * 1024) { setNotice({ tone: 'error', text: 'The file is larger than 5 MB.' }); return; }
        const bytes = new Uint8Array(await file.arrayBuffer());
        let binary = ''; for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        result = await call<Detail>('library/upload', { method: 'POST', body: { file_name: file.name, content_base64: btoa(binary), title: title.trim() || null, category, scope_node_id: scope } });
      } else {
        if (!title.trim() || !body.trim()) { setNotice({ tone: 'error', text: 'Enter a title and the knowledge text.' }); return; }
        const payload = { title: title.trim(), body, category, scope_node_id: scope };
        result = record ? await call<Detail>(`library/${record.record_id}`, { method: 'PUT', body: payload }) : await call<Detail>('library', { method: 'POST', body: payload });
      }
      if (!result.ok || !result.data) { setNotice({ tone: 'error', text: result.detail }); return; }
      router.push(`/library/${result.data.record_id}?saved=1`); router.refresh(); onClose();
    } finally { setBusy(false); }
  }
  return <section className="ws-panel" aria-labelledby="editor-title">
    <h2 id="editor-title">{mode === 'upload' ? 'Upload a document' : record ? 'Edit knowledge' : 'New knowledge'}</h2>
    <p className="ws-muted">{mode === 'upload' ? 'BRI reads the text of a .txt, .md, .docx or .pdf file (up to 5 MB). Scanned documents without text cannot be read. The text becomes a draft you can check and edit.'
      : record ? 'Saving creates a new version as a draft. A published version stays visible until the new version is published.' : 'Knowledge starts as a draft. Submit it for review when it is ready.'}</p>
    <form className="ws-form" onSubmit={save} noValidate>
      <label>Title{mode === 'upload' ? ' (optional: the file name is used otherwise)' : ''}<input value={title} maxLength={200} onChange={e => setTitle(e.target.value)} /></label>
      {mode === 'upload' ? <label>File<input type="file" accept=".txt,.md,.docx,.pdf,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label>
        : <label>Knowledge<textarea value={body} rows={12} maxLength={200000} onChange={e => setBody(e.target.value)} placeholder="Write the knowledge in plain language: what applies, when and why." /></label>}
      <div className="ws-grid-2">
        <label>Category<select value={category} onChange={e => setCategory(e.target.value)}>{Object.entries(CATEGORY_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label>Department or team<select value={scope} onChange={e => setScope(e.target.value)}>{units.map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth ?? 0)}{u.name}</option>)}</select></label>
      </div>
      <p className="ws-muted">People with read access to this unit (or a unit above it) can read the knowledge once it is published.</p>
      <NoticeLine notice={notice} />
      <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy}>{busy ? (mode === 'upload' ? 'Reading the document…' : 'Saving…') : mode === 'upload' ? 'Upload and create draft' : 'Save draft'}</button>
        <button className="ws-button secondary" type="button" onClick={onClose} disabled={busy}>Cancel</button></div>
    </form>
  </section>;
}

export function KnowledgeRecord({ recordId, saved }: { recordId: string; saved: boolean }) {
  const [record, setRecord] = useState<Detail | null>(null);
  const [units, setUnits] = useState<(Unit & { depth: number })[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(saved ? { tone: 'success', text: 'Saved as a draft.' } : null);
  const [editing, setEditing] = useState(false);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    const [r, l] = await Promise.all([call<Detail>(`library/${recordId}`), call<Listing>('library?status=draft')]);
    if (!r.ok || !r.data) { setError(r.status === 404 ? 'This knowledge is not available to you.' : r.detail); return; }
    setRecord(r.data); setError(null);
    if (l.ok && l.data) { const tree = unitTree(l.data.units); setUnits(tree.filter(u => l.data!.permissions['knowledge:propose']?.includes(u.node_id))); }
  }, [recordId]);
  useEffect(() => { void load(); }, [load]);
  async function act(action: string) {
    setBusy(true); setNotice(null);
    const result = await call<Detail>(`library/${recordId}/${action}`, { method: 'POST', body: { comment: comment.trim() || null } });
    setBusy(false);
    if (!result.ok || !result.data) { setNotice({ tone: 'error', text: result.detail }); return; }
    setRecord(result.data); setComment('');
    setNotice({ tone: 'success', text: { submit: 'Submitted for review. A reviewer other than you decides.', approve: 'Approved. It can now be published.',
      reject: 'Changes requested. The author can edit and resubmit.', publish: 'Published. People with read access can now find it, and BRI AI can use it.',
      withdraw: 'Withdrawn. It is no longer visible to readers or BRI AI.', archive: 'Archived.', restore: 'Restored as a draft.' }[action] ?? 'Done.' });
  }
  if (error) return <p className="ws-notice error" role="alert">{error}</p>;
  if (!record) return <p className="ws-muted" role="status">Loading…</p>;
  const decisions = record.actions.filter(a => a !== 'edit');
  return <div className="ws-page">
    <p className="ws-back"><Link href="/library">← Knowledge library</Link></p>
    <section className="ws-panel ws-record" aria-labelledby="record-title">
      <div className="ws-record-head"><h2 id="record-title">{record.title}</h2><Status status={record.status} /></div>
      <p className="ws-record-meta">{CATEGORY_LABELS[record.category] ?? record.category} · {record.scope_name || 'Organisation'} · Version {record.version}
        {record.published_version && record.published_version !== record.version ? ` · Version ${record.published_version} is published` : ''}</p>
      <div className="ws-body">{record.body.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
      <dl className="ws-facts">
        <div><dt>Source</dt><dd>{record.source.kind === 'document' ? `Document: ${record.source.file_name}` : 'Written in BRI'}</dd></div>
        <div><dt>Owner</dt><dd>{record.owner_is_me ? 'You' : 'A colleague'}</dd></div>
        <div><dt>Created</dt><dd>{formatWhen(record.created_at)}</dd></div>
        <div><dt>Last change</dt><dd>{formatWhen(record.updated_at)}</dd></div>
      </dl>
      <NoticeLine notice={notice} />
      {(decisions.length > 0 || record.actions.includes('edit')) && <div className="ws-decide">
        {(decisions.includes('reject') || decisions.includes('approve')) && <label>Comment for the author{decisions.includes('reject') ? ' (required when requesting changes)' : ''}
          <textarea rows={3} maxLength={1000} value={comment} onChange={e => setComment(e.target.value)} /></label>}
        <div className="ws-actions">
          {record.actions.includes('edit') && <button className="ws-button secondary" type="button" onClick={() => setEditing(!editing)} disabled={busy}>Edit</button>}
          {decisions.map(a => <button key={a} type="button" disabled={busy} className={`ws-button ${['withdraw', 'archive'].includes(a) ? 'danger' : a === 'reject' ? 'secondary' : ''}`}
            onClick={() => void act(a)}>{ACTION_LABELS[a] ?? a}</button>)}
        </div>
        {record.status === 'in_review' && !decisions.includes('approve') && <p className="ws-muted">Waiting for a reviewer. You cannot review knowledge you submitted yourself.</p>}
      </div>}
    </section>
    {editing && <EditorPanel mode="edit" record={record} units={units.length ? units : [{ node_id: record.scope_node_id, name: record.scope_name, node_type: '', parent_node_id: null, depth: 0 }]}
      onClose={() => { setEditing(false); void load(); }} />}
    {record.history.length > 0 && <section className="ws-panel" aria-labelledby="history-title">
      <h2 id="history-title">History</h2>
      <ol className="ws-history">{record.history.map((h, i) => <li key={i}><strong>{HISTORY_LABELS[h.action] ?? h.action}</strong> · version {h.version} · {h.by_me ? 'you' : 'a colleague'} · {formatWhen(h.at)}
        {h.comment && <blockquote>{h.comment}</blockquote>}</li>)}</ol>
    </section>}
  </div>;
}
