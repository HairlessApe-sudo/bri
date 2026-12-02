'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';
import { PageHeading, StateMessage, useRemote } from '@/components/data-state';
import { SourceProvenance } from '@/components/source-provenance';
import { selectKnowledgeScope } from '@/lib/protected-knowledge.mjs';
import type { KnowledgeRecord, OrganizationStructure, SearchResult } from '@/lib/api';

export function ProtectedKnowledgeWorkspace({ apiBase }: { apiBase: string }) {
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState('');
  const [revision, setRevision] = useState(0);
  const [tab, setTab] = useState('knowledge');
  const structure = useRemote<OrganizationStructure>(`${apiBase}/organizations/structure`, revision);
  const records = useRemote<KnowledgeRecord[]>(`${apiBase}/knowledge`, revision);
  const search = useRemote<SearchResult>(query ? `${apiBase}/knowledge/search?q=${encodeURIComponent(query)}` : null, revision);
  const error = structure.error ?? records.error ?? search.error;
  const loading = structure.loading || records.loading || Boolean(query && search.loading);
  let selected: { records: KnowledgeRecord[]; search: SearchResult | null } | null = null;
  let selectionError: Error | null = null;
  if (!error && !loading && structure.data && records.data) {
    try { selected = selectKnowledgeScope(structure.data, records.data, search.data, scope); }
    catch (failure) { selectionError = failure as Error; }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.trim() || !selected) return;
    setQuery(draft.trim());
    setRevision(value => value + 1);
  }
  return <>
    <PageHeading eyebrow="WORKSPACE / KNOWLEDGE" title="Validated knowledge" description="Read approved records and follow search evidence to its protected record and source provenance." />
    <p>Read-only: submission and review writes remain disabled (A19.3 held). A18 unified migrations 0035/0036 are not installed. The proposals collection is not allowlisted by this proxy.</p>
    <div className="panel-toolbar" aria-label="Knowledge sections">
      <button type="button" aria-pressed={tab === 'knowledge'} onClick={() => setTab('knowledge')}>Knowledge</button>
      <button type="button" aria-pressed={tab === 'submission'} onClick={() => setTab('submission')}>Submission · unavailable</button>
      <button type="button" aria-pressed={tab === 'review'} onClick={() => setTab('review')}>Review · unavailable</button>
    </div>
    {tab !== 'knowledge' ? <section className="content-panel" role="status">
      <h2>{tab === 'submission' ? 'Submission' : 'Review'} is unavailable in this read-only workspace</h2>
      {tab === 'submission' ? <p>Source intake and proposal creation require separately authorized write endpoints, source/extraction access and the corresponding installed workflow. Hosted-development writes remain disabled; A19.3 is held.</p>
        : <p>The older API has GET /v1/knowledge/proposals, requiring knowledge:review at exact scopes. This proxy does not allowlist that collection, so no proposal list is requested. Decisions require separately authorized writes, a pending proposal and an independent reviewer; writes remain disabled and A19.3 is held.</p>}
      <p>A18 unified knowledge is not installed here: migrations 0035/0036 and their runtime dependencies are unavailable. This screen uses the older validated-search API only, not unified search or its submission/review workflow.</p>
    </section> : <>
      <section className="search-hero">
        <h2>Search approved evidence</h2>
        <p>Legacy validated search searches the server-authorized knowledge set. Exact scope below filters the displayed records and matching citations only, not the server query. No parent/child access is inferred.</p>
        <StateMessage loading={structure.loading || records.loading} error={structure.error ?? records.error}>
          {structure.data && records.data && <label>Exact scope <select aria-label="Exact scope" value={scope} onChange={event => setScope(event.target.value)}>
            <option value="">All server-authorized knowledge</option>
            {structure.data.nodes.map(node => <option key={node.node_id} value={node.node_id}>{node.display_name} · {node.node_id}</option>)}
          </select></label>}
        </StateMessage>
        <form className="knowledge-search" onSubmit={submit}>
          <label className="sr-only" htmlFor="protected-knowledge-query">Search validated knowledge</label>
          <input id="protected-knowledge-query" value={draft} onChange={event => setDraft(event.target.value)} maxLength={512} placeholder="Search approved records…" />
          <button type="submit" disabled={!draft.trim() || !selected}>Search →</button>
        </form>
        <button type="button" onClick={() => setRevision(value => value + 1)}>Refresh authorized evidence</button>
      </section>
      <StateMessage loading={loading} error={error ?? selectionError}>
        {selected && <>
          {query && selected.search && <section className="content-panel search-results" aria-live="polite">
            <h2>Search results · “{query}”</h2>
            <p>Server evidence status: {selected.search.status}</p>
            {scope && <p>Exact-scope citation view. The cross-scope generated answer is hidden; status above describes the full server search.</p>}
            {selected.search.answer && <p className="search-answer">{selected.search.answer}</p>}
            {!selected.search.citations.length && <p>No matching citations in this view. No answer is inferred.</p>}
            {selected.search.citations.map((citation, index) => <article className="citation-row" key={`${citation.record_id}:${index}`}>
              <Link href={`/knowledge/${encodeURIComponent(citation.record_id)}`}>{citation.title}</Link>
              <p className="citation-excerpt">{citation.excerpt}</p>
              <p>Version {citation.source_version} · {citation.source_location}</p>
              <SourceProvenance source={citation} showLegacyDigest />
              <Link href={`/sources/${encodeURIComponent(citation.record_id)}`}>Inspect source provenance →</Link>
            </article>)}
          </section>}
          <section className="content-panel knowledge-list-panel"><h2>Available approved records</h2>
            {!selected.records.length && <p>No approved records are available in this view.</p>}
            {selected.records.map(record => <article className="knowledge-item" key={record.record_id}>
              <div><Link className="knowledge-title" href={`/knowledge/${encodeURIComponent(record.record_id)}`}>{record.title}</Link>
                <p>{record.content.slice(0, 180)}{record.content.length > 180 ? '…' : ''}</p>
                <p>{record.validation_state} · Exact scope {record.scope_id}</p></div>
              <Link className="source-pill" href={`/sources/${encodeURIComponent(record.record_id)}`}>Source · {record.source_version} ↗</Link>
            </article>)}
          </section>
        </>}
      </StateMessage>
    </>}
  </>;
}
