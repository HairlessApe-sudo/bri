// Legacy /knowledge/search has no scope parameter. Narrow only its display,
// never claim a client selection changes the server authorization boundary.
export function selectKnowledgeScope(structure, records, search, scope) {
  if (scope && !structure.nodes.some(node => node.node_id === scope)) {
    throw new Error('The selected exact scope is no longer authorized. Select an available scope.');
  }
  if (!scope) return { records, search };
  const selected = records.filter(record => record.scope_id === scope);
  const ids = new Set(selected.map(record => record.record_id));
  return {
    records: selected,
    search: search ? { ...search, answer: null, citations: search.citations.filter(citation => ids.has(citation.record_id)) } : null,
  };
}

const line = value => String(value ?? '').replace(/[\r\n]+/g, ' ').trim();

// Export only what the server returned for this search and the visible view.
// It is a report of evidence, not a new answer or an authorization claim.
export function formatSearchEvidenceMarkdown({ query, search, scope = '', exportedAt = new Date().toISOString() }) {
  if (!search || !Array.isArray(search.citations)) throw new Error('No verified search result is available to export.');
  const out = [
    '# BRI knowledge search evidence', '',
    `- Query: ${line(query)}`,
    `- Server evidence status: ${line(search.status)} (${searchStatusInfo(search.status).label})`,
    `- View: ${scope ? `exact scope ${line(scope)} (display filter only)` : 'all server-authorized knowledge'}`,
    `- Exported: ${exportedAt}`,
    `- Citations: ${search.citations.length}`, '',
  ];
  if (search.answer) out.push('## Server answer', '', line(search.answer), '');
  out.push('## Citations', '');
  if (!search.citations.length) out.push('No matching citations in this view. No answer is inferred.', '');
  search.citations.forEach((citation, index) => {
    out.push(`### ${index + 1}. ${line(citation.title)}`, '',
      `> ${line(citation.excerpt)}`, '',
      `- Record: ${line(citation.record_id)}`,
      `- Source version: ${line(citation.source_version)} · ${line(citation.source_location)}`);
    for (const key of ['source_id', 'source_version_id', 'extraction_id', 'content_sha256']) {
      if (citation[key]) out.push(`- ${key}: ${line(citation[key])}`);
    }
    out.push('');
  });
  out.push('---', 'Exported from the BRI protected workspace. Evidence reflects the authorization of the exporting session at export time.');
  return out.join('\n');
}

// Plain-language meaning of the server's literal evidence status.
const SEARCH_STATUS = Object.freeze({
  supported: { label: 'Supported by evidence', tone: 'positive', explanation: 'One consistent passage in current approved knowledge matches your question. Read the cited source before relying on it.' },
  conflicting: { label: 'Conflicting evidence', tone: 'warning', explanation: 'Equally strong passages say different things. BRI does not choose between them; compare the cited sources.' },
  outdated: { label: 'Only outdated evidence', tone: 'warning', explanation: 'Matches exist only in superseded source versions. They are shown for traceability, not as current guidance.' },
  insufficient: { label: 'Insufficient evidence', tone: 'neutral', explanation: 'No approved passage you are authorized to read matches closely enough. BRI does not infer an answer. Try specific terms used in the source documents.' },
});

export function searchStatusInfo(status) {
  return SEARCH_STATUS[status] ?? { label: 'Unrecognised result status', tone: 'neutral', explanation: 'The result is shown as returned by the server without interpretation.' };
}

const TERM = /[\p{L}\p{N}]{3,}/gu;
// Split text into plain segments for safe React rendering (no HTML injection).
export function highlightSegments(text, query) {
  const source = String(text ?? '');
  const terms = [...new Set((String(query ?? '').toLocaleLowerCase().match(TERM) ?? []))].slice(0, 12);
  if (!terms.length || !source) return [{ text: source, match: false }];
  const escaped = terms.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`(${escaped.join('|')})`, 'giu');
  return source.split(pattern).filter(Boolean).map(part => ({ text: part, match: terms.includes(part.toLocaleLowerCase()) }));
}

export function scopeLabels(structure) {
  return new Map((structure?.nodes ?? []).map(node => [node.node_id, node.display_name]));
}

// Display-only narrowing of already-authorized records; never a server query.
export function filterRecords(records, text) {
  const needle = String(text ?? '').trim().toLocaleLowerCase();
  if (!needle) return records;
  return records.filter(record => `${record.title} ${record.content}`.toLocaleLowerCase().includes(needle));
}
