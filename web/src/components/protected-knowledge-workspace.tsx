'use client';

import Link from 'next/link';
import { ProductWorkflows, type WorkflowView, type WorkflowSelection } from '@/components/product-workflows';
import { useState, type FormEvent } from 'react';
import { PageHeading, StateMessage, useRemote } from '@/components/data-state';
import { SourceProvenance } from '@/components/source-provenance';
import { formatSearchEvidenceMarkdown, selectKnowledgeScope } from '@/lib/protected-knowledge.mjs';
import type { KnowledgeRecord, OrganizationStructure, SearchResult } from '@/lib/api';

export function ProtectedKnowledgeWorkspace({ apiBase, view = 'knowledge', workflowsEnabled = false, selection }: { apiBase: string; view?: WorkflowView; workflowsEnabled?: boolean; selection?: WorkflowSelection }) {
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState('');
  const [revision, setRevision] = useState(0);
  const tab = view;
  const structure = useRemote<OrganizationStructure>(tab === 'knowledge' ? `${apiBase}/organizations/structure` : null, revision);
  const records = useRemote<KnowledgeRecord[]>(tab === 'knowledge' ? `${apiBase}/knowledge` : null, revision);
  const search = useRemote<SearchResult>(query ? `${apiBase}/knowledge/search?q=${encodeURIComponent(query)}` : null, revision);
  const error = structure.error ?? records.error ?? search.error;
  const loading = structure.loading || records.loading || Boolean(query && search.loading);
  let selected: { records: KnowledgeRecord[]; search: SearchResult | null } | null = null;
  let selectionError: Error | null = null;
  if (!error && !loading && structure.data && records.data) {
    try { selected = selectKnowledgeScope(structure.data, records.data, search.data, scope); }
    catch (failure) { selectionError = failure as Error; }
  }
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
    if (!draft.trim() || !canSearch || loading) return;
    setQuery(draft.trim());
    setRevision(value => value + 1);
  }
  return <>
    <PageHeading eyebrow="WORKSPACE / KNOWLEDGE" title={tab === 'submit' ? 'Source submission' : tab === 'reviews' ? 'Independent review' : tab === 'classification' ? 'Classification catalogue' : 'Knowledge Base'} description={tab === 'knowledge' ? 'Read approved records and follow search evidence to its protected record and source provenance.' : 'Use protected source workflows with exact permissions; no operation grants publication or additional access.'} />
    {!workflowsEnabled && <p role="status">Document submission, classification and review are not enabled in this environment. Authorized knowledge search, records and source information remain available.</p>}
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
          <button type="submit" disabled={!draft.trim() || !canSearch || loading}>Search →</button>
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
            <div className="export-row"><button type="button" onClick={() => exportSearch(selected!.search!)}>Export search evidence (Markdown)</button></div>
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
