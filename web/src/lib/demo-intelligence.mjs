export const intelligenceProfiles = [
  { id: 'decision', title: 'Decision Support', framing: 'Decision evidence brief', prompt: 'What evidence should inform a case-management decision?' },
  { id: 'portfolio', title: 'Software and Portfolio Assessment', framing: 'Software and portfolio evidence review', prompt: 'What evidence describes software overlap and portfolio assessment?' },
  { id: 'strategy', title: 'Strategic and Long-Term Planning', framing: 'Long-term planning evidence brief', prompt: 'What evidence supports service priorities and long-term planning?' },
];

/** Published records within an exact node subtree; omitted selection means all. */
export function filterEvidence(records, nodes, options = {}) {
  const { scope = 'all', search = '', selectedIds } = options;
  const allowed = new Set(scope === 'all' ? nodes.map(n => n.id) : nodes.filter(n => n.id === scope).map(n => n.id));
  let previous;
  do {
    previous = allowed.size;
    for (const node of nodes) if (allowed.has(node.parentId)) allowed.add(node.id);
  } while (previous !== allowed.size);
  const needle = search.trim().toLowerCase();
  return records.filter(record => record.status === 'Published' && allowed.has(record.nodeId)
    && (selectedIds === undefined || selectedIds.includes(record.id))
    && `${record.title} ${record.description} ${record.content} ${record.source}`.toLowerCase().includes(needle));
}
export function createEvidenceReport(records, nodes, options = {}) {
  const question = (options.question || '').trim();
  if (!question) throw new Error('Enter a question.');
  if (question.length > 1000) throw new Error('Keep the question within 1000 characters.');
  const profile = intelligenceProfiles.find(p => p.id === (options.profile || 'decision'));
  if (!profile) throw new Error('Choose a supported profile.');
  const stop = new Set(['and', 'the', 'for', 'are', 'can', 'our', 'how', 'why', 'not', 'its', 'into', 'describes', 'supports', 'what', 'which', 'should', 'would', 'could', 'with', 'from', 'that', 'this', 'does', 'have', 'evidence', 'inform']);
  const terms = [...new Set(question.toLowerCase().match(/[a-z0-9]{3,}/g) || [])].filter(t => !stop.has(t));
  const candidates = filterEvidence(records, nodes, options);
  const evidence = candidates.map(record => {
    const words = new Set(`${record.title} ${record.description} ${record.content}`.toLowerCase().match(/[a-z0-9]{3,}/g) || []);
    const matchedTerms = terms.filter(term => words.has(term));
    return { id: record.id, title: record.title, source: record.source, version: record.version, location: record.location,
      snippet: record.evidence[0], matchedTerms, score: matchedTerms.length, href: `/preview/knowledge?record=${encodeURIComponent(record.id)}` };
  }).filter(item => item.score > 0 && item.snippet).sort((a, b) => b.score - a.score || a.id.localeCompare(b.id));
  return { title: profile.framing, profile: profile.title, question, scope: options.scope || 'all',
    method: 'Illustrative deterministic report · fixed fictional evidence only. Keyword matching, not AI; no external model or network request.',
    limitation: 'Quoted evidence is not an answer, recommendation, purchase approval or prediction. Relevance is a keyword overlap, not a verified conclusion. No unsupported conclusions are generated.',
    evidence, considered: candidates.length };
}
export function reportText(report) {
  return [report.title, report.method, `Profile: ${report.profile}`, `Question (user supplied): ${report.question}`, `Scope: ${report.scope}`,
    `Published context records considered: ${report.considered}`, report.limitation,
    ...(report.evidence.length ? report.evidence.map((item, index) => `[${index + 1}] ${item.title}\n${item.snippet}\nSource: ${item.source} · version ${item.version} · ${item.location}\nRecord: ${item.href}`) : ['No matching published evidence. Try another question, scope or context selection.'])].join('\n\n');
}
