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
    `- Server evidence status: ${line(search.status)}`,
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
