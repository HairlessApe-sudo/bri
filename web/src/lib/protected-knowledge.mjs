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
