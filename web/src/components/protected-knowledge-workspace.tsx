'use client';

import Link from 'next/link';
import { ProductWorkflows, type WorkflowView, type WorkflowSelection } from '@/components/product-workflows';
import { useState, type FormEvent } from 'react';
import { PageHeading, StateMessage, useRemote } from '@/components/data-state';
import { SourceProvenance } from '@/components/source-provenance';
import { filterRecords, formatSearchEvidenceMarkdown, highlightSegments, scopeLabels, searchStatusInfo, selectKnowledgeScope } from '@/lib/protected-knowledge.mjs';
import type { KnowledgeRecord, OrganizationStructure, SearchResult } from '@/lib/api';

export function ProtectedKnowledgeWorkspace({ apiBase, view = 'knowledge', workflowsEnabled = false, selection }: { apiBase: string; view?: WorkflowView; workflowsEnabled?: boolean; selection?: WorkflowSelection }) {
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState('');
  const [revision, setRevision] = useState(0);
  const [searchRevision, setSearchRevision] = useState(0);
  const [recordFilter, setRecordFilter] = useState('');
  const tab = view;
  const structure = useRemote<OrganizationStructure>(tab === 'knowledge' ? `${apiBase}/organizations/structure` : null, revision);
  const records = useRemote<KnowledgeRecord[]>(tab === 'knowledge' ? `${apiBase}/knowledge` : null, revision);
  const search = useRemote<SearchResult>(query ? `${apiBase}/knowledge/search?q=${encodeURIComponent(query)}` : null, revision + searchRevision);
  // Base reads gate the page; a search problem stays inside the results panel.
  const error = structure.error ?? records.error;
  const loading = structure.loading || records.loading;
  const searching = Boolean(query && search.loading);
  let selected: { records: KnowledgeRecord[]; search: SearchResult | null } | null = null;
  let selectionError: Error | null = null;
  if (!error && !loading && structure.data && records.data) {
    try { selected = selectKnowledgeScope(structure.data, records.data, searching || search.error ? null : search.data, scope); }
    catch (failure) { selectionError = failure as Error; }
  }
  const labels = scopeLabels(structure.data);
  const scopeName = (id: string) => labels.get(id) ?? id;
  // A failed search must not disable its own recovery control. Base reads
  // still gate admission; result visibility remains fail-closed above.
  let canSearch = false;
  if (!structure.loading && !records.loading && !structure.error && !records.error && structure.data && records.data) {
    try { selectKnowledgeScope(structure.data, records.data, null, scope); canSearch = true; }
    catch { /* Refresh an unavailable exact scope before searching. */ }
  }
  function exportSearch(result: SearchResult) {
    const markdown = formatSearchEvidenceMarkdown({ query, search: result, scope });
    const url = URL.createObjectURL(new Blob([markdown], { type: 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url; link.download = 'bri-search-evidence.md'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.trim() || !canSearch || loading || searching) return;
    setQuery(draft.trim());
    setSearchRevision(value => value + 1);
  }
  function clearSearch() { setDraft(''); setQuery(''); }
  return <>
    <PageHeading eyebrow="WORKSPACE / KNOWLEDGE" title={tab === 'submit' ? 'Source submission' : tab === 'reviews' ? 'Independent review' : tab === 'classification' ? 'Classification catalogue' : 'Knowledge Base'} description={tab === 'knowledge' ? 'Read approved records and follow search evidence to its protected record and source provenance.' : 'Use protected source workflows with exact permissions; no operation grants publication or additional access.'} />
    {!workflowsEnabled && <p role="status" className="availability-note">Document submission, classification and review are not enabled in this environment. Authorized knowledge search, records and source information remain available.</p>}
    <nav className="panel-toolbar" aria-label="Knowledge sections">
      <Link href="/knowledge" aria-current={tab === 'knowledge' ? 'page' : undefined}>Knowledge</Link>
      {workflowsEnabled ? <>
        <Link href="/knowledge?view=submit" aria-current={tab === 'submit' ? 'page' : undefined}>Submission</Link>
        <Link href="/knowledge?view=reviews" aria-current={tab === 'reviews' ? 'page' : undefined}>Review</Link>
        <Link href="/knowledge?view=classification" aria-current={tab === 'classification' ? 'page' : undefined}>Classification</Link>
      </> : <>
        <span aria-disabled="true">Submission · unavailable</span>
        <span aria-disabled="true">Review · unavailable</span>
        <span aria-disabled="true">Classification · unavailable</span>
      </>}
    </nav>
    {tab !== 'knowledge' ? <ProductWorkflows key={tab} view={tab} enabled={workflowsEnabled} selection={selection} /> : <>
      <section className="search-hero">
        <h2>Search approved knowledge</h2>
        <p>Ask a question or use terms from your organisation’s documents. Results only cite approved records you are authorized to read, with a link to each source version.</p>
        <StateMessage loading={structure.loading || records.loading} error={structure.error ?? records.error}>
          {structure.data && records.data && <label className="scope-select">Organisational scope <select aria-label="Exact scope" value={scope} onChange={event => setScope(event.target.value)}>
            <option value="">All knowledge available to you</option>
            {structure.data.nodes.map(node => <option key={node.node_id} value={node.node_id}>{node.display_name}</option>)}
          </select></label>}
        </StateMessage>
        <form className="knowledge-search" onSubmit={submit} role="search">
          <label className="sr-only" htmlFor="protected-knowledge-query">Search approved knowledge</label>
          <input id="protected-knowledge-query" type="search" value={draft} onChange={event => setDraft(event.target.value)} maxLength={512} placeholder="e.g. vergunning termijn, subsidie voorwaarden…" autoComplete="off" />
          <button type="submit" disabled={!draft.trim() || !canSearch || loading || searching}>{searching ? 'Searching…' : 'Search →'}</button>
        </form>
        <div className="search-hero-actions">
          {query && <button type="button" className="text-button" onClick={clearSearch}>Clear search</button>}
          <button type="button" className="text-button" onClick={() => setRevision(value => value + 1)}>Refresh</button>
        </div>
        {scope && <p className="field-hint">Scope filters what is displayed. It does not widen or narrow your server-side access.</p>}
      </section>
      <StateMessage loading={loading} error={error ?? selectionError}>
        {selected && <>
          {query && <section className="content-panel search-results" aria-live="polite" aria-busy={searching}>
            <div className="panel-toolbar"><div><p className="section-kicker">SEARCH RESULTS</p><h2>“{query}”</h2></div>
              {selected.search && !searching && <span className={`status-pill status-${searchStatusInfo(selected.search.status).tone}`}>{searchStatusInfo(selected.search.status).label}</span>}</div>
            {searching && <div className="state-message" role="status"><span className="spinner" />Searching approved knowledge…</div>}
            {!searching && search.error && <div className="state-message state-error" role="alert">
              <strong>{(search.error as Error & { status?: number }).status === 403 ? 'Search not authorized' : 'Search could not be completed'}</strong>
              <span>{search.error.message}</span>
              <button type="button" className="text-button" onClick={() => setSearchRevision(value => value + 1)}>Try again</button>
            </div>}
            {!searching && selected.search && <>
              <p className="panel-copy">{searchStatusInfo(selected.search.status).explanation}</p>
              {scope && <p className="field-hint">Showing citations within {scopeName(scope)} only. The server-generated answer is hidden in a scoped view.</p>}
              {selected.search.answer && <blockquote className="search-answer"><p className="section-kicker">MATCHING PASSAGE · literal, not generated</p>{selected.search.answer}</blockquote>}
              {!selected.search.citations.length && <p className="inline-empty">No matching citations in this view. No answer is inferred.</p>}
              {selected.search.citations.length > 0 && <p className="result-count">{selected.search.citations.length} cited passage{selected.search.citations.length === 1 ? '' : 's'}</p>}
              {selected.search.citations.map((citation, index) => <article className="citation-row" key={`${citation.record_id}:${index}`}>
                <Link className="knowledge-title" href={`/knowledge/${encodeURIComponent(citation.record_id)}`}>{citation.title}</Link>
                <p className="citation-excerpt">{highlightSegments(citation.excerpt, query).map((part, i) => part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>)}</p>
                <p className="citation-meta">Source version {citation.source_version} · {citation.source_location}</p>
                <details><summary>Provenance</summary><SourceProvenance source={citation} showLegacyDigest /></details>
                <Link className="text-link" href={`/sources/${encodeURIComponent(citation.record_id)}`}>Inspect source provenance →</Link>
              </article>)}
              <div className="export-row"><button type="button" onClick={() => exportSearch(selected!.search!)}>Export search evidence (Markdown)</button></div>
            </>}
          </section>}
          <section className="content-panel knowledge-list-panel">
            <div className="panel-toolbar"><div><p className="section-kicker">APPROVED RECORDS</p><h2>Available approved records</h2></div><span className="count-pill">{selected.records.length}</span></div>
            {selected.records.length > 4 && <label className="record-filter">Filter listed records <input type="search" value={recordFilter} onChange={event => setRecordFilter(event.target.value)} placeholder="Title or text…" /></label>}
            {!selected.records.length && <div className="inline-empty"><strong>No approved records are available in this view.</strong> Records appear after a source is processed, independently reviewed and published, and your account is granted access to its scope. Unprocessed or unreviewed documents are never listed or searchable.</div>}
            {filterRecords(selected.records, recordFilter).map((record: KnowledgeRecord) => <article className="knowledge-item" key={record.record_id}>
              <div><Link className="knowledge-title" href={`/knowledge/${encodeURIComponent(record.record_id)}`}>{record.title}</Link>
                <p>{record.content.slice(0, 180)}{record.content.length > 180 ? '…' : ''}</p>
                <p className="citation-meta"><span className={`status-pill ${record.validation_state === 'approved' ? 'status-positive' : 'status-neutral'}`}>{record.validation_state === 'approved' ? 'Approved' : record.validation_state}</span> {scopeName(record.scope_id)}</p></div>
              <Link className="source-pill" href={`/sources/${encodeURIComponent(record.record_id)}`}>Source · {record.source_version} ↗</Link>
            </article>)}
            {recordFilter && !filterRecords(selected.records, recordFilter).length && <p className="inline-empty">No listed record matches “{recordFilter}”.</p>}
          </section>
        </>}
      </StateMessage>
    </>}
  </>;
}
