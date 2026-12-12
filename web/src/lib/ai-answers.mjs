// Ask BRI: request validation, strict response parsing and report export.
// Everything shown comes from the BRI API answer contract (answer-v2); anything that does
// not match it exactly is rejected rather than partially displayed.

export const ANSWER_PROFILES = Object.freeze([
  { id: 'decision-support', name: 'Decision Support', version: '1.1.0', report: ['Decision context', 'Answer', 'Findings and evidence', 'Conflicts', 'Knowledge gaps', 'Assumptions', 'Human decisions'] },
  { id: 'software-portfolio', name: 'Software Request', version: '1.1.0', report: ['Request context', 'Answer', 'Findings and evidence', 'Conflicts', 'Knowledge gaps', 'Assumptions', 'Human decisions'] },
  { id: 'strategic-planning', name: 'Long-term Plan', version: '1.1.0', report: ['Planning question', 'Answer', 'Findings and evidence', 'Conflicts', 'Knowledge gaps', 'Assumptions', 'Human decisions'] },
]);

export const REASONS = Object.freeze({
  no_matching_evidence: 'No authorized, approved knowledge in this organisation unit matched the question.',
  provider_unavailable: 'The answer service is not available right now.',
  provider_failed: 'The answer service did not respond in time or returned an error. Nothing was shown.',
  invalid_output: 'The generated answer did not meet BRI’s evidence rules (for example a quote that is not in the cited source), so it was withheld.',
  provider_abstained: 'The answer service declined to answer from this evidence.',
  egress_not_approved: 'External AI processing is not approved in this environment.',
  daily_budget_reached: 'The daily AI budget has been reached. Try again tomorrow.',
  monthly_budget_reached: 'The monthly AI budget has been reached.',
  ai_disabled: 'AI is turned off for your organisation. Knowledge search, records, sources and the deterministic evidence briefs remain available.',
  ai_unavailable: 'BRI AI is temporarily unavailable. Nothing was sent. Knowledge search and the deterministic evidence briefs remain available.',
  custom_ai_unavailable: 'Your organisation is set to use its own AI configuration, which is not available yet. BRI does not switch to BRI AI on your organisation’s behalf.',
  cost_limit: 'The question would exceed the per-question cost limit.',
  input_limit: 'The relevant evidence is too large for one question. Narrow the question or the organisation unit.',
  output_limit: 'The generated answer was too long and was withheld.',
  shield_blocked: 'The Privacy Shield blocked this evidence from AI processing.',
  shield_modified_input: 'The Privacy Shield changed the evidence in a way that could not be verified.',
  evidence_unavailable_or_changed: 'The evidence changed or is no longer available to you. Ask again.',
  dependency_failed: 'The evidence could not be verified. Ask again.',
  disabled: 'Question answering is disabled.',
  invalid_request: 'The question could not be processed.',
  invalid_configuration: 'Question answering is not configured correctly.',
  prompt_unavailable: 'The answer policy is unavailable.',
  missing_evidence: 'No evidence was available.',
  invalid_usage: 'Usage accounting did not match; the answer was withheld.',
  shield_unverified: 'The Privacy Shield attestation could not be verified.',
});

export class AnswerInputError extends Error {}

export function parseQuestion(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new AnswerInputError('Invalid request.');
  const keys = Object.keys(value).sort().join(',');
  if (keys !== 'profile_id,question,scope_node_id') throw new AnswerInputError('Invalid request.');
  const question = typeof value.question === 'string' ? value.question.normalize('NFC').trim() : '';
  if (question.length < 3 || question.length > 512 || /[\u0000-\u0008\u000b-\u001f\u007f]/.test(question)) throw new AnswerInputError('Enter a question of 3 to 512 characters.');
  if (typeof value.scope_node_id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value.scope_node_id)) throw new AnswerInputError('Choose an organisation unit.');
  if (!ANSWER_PROFILES.some(p => p.id === value.profile_id)) throw new AnswerInputError('Choose an intelligence profile.');
  return { question, scope_node_id: value.scope_node_id, profile_id: value.profile_id };
}

const str = (v, max) => typeof v === 'string' && v.length <= max;
const strList = (v, maxItems, max) => Array.isArray(v) && v.length <= maxItems && v.every(x => str(x, max) && x.length > 0);
const cites = (v, min, max, known) => Array.isArray(v) && v.length >= min && v.length <= max && v.every(c => known.has(c)) && new Set(v).size === v.length;

export function parseAnswerResponse(body) {
  const fail = () => { throw new Error('Unexpected answer response.'); };
  if (!body || typeof body !== 'object') fail();
  const { status, generation } = body;
  if (!['answered', 'insufficient_evidence', 'abstained'].includes(status) || !['deterministic', 'external-model'].includes(generation)) fail();
  if (!str(body.question, 512) || !str(body.scope_id, 128) || !str(body.generated_at, 40) || !body.profile || !ANSWER_PROFILES.some(p => p.id === body.profile.id)) fail();
  if (body.reason !== null && body.reason !== undefined && !str(body.reason, 64)) fail();
  if (!Array.isArray(body.evidence) || body.evidence.length > 16) fail();
  const evidence = body.evidence.map(e => {
    if (!e || !/^E[1-9][0-9]?$/.test(e.citation) || !str(e.record_id, 128) || !str(e.title, 300) || !str(e.text, 4000)
      || !str(e.source_location, 300) || !str(e.source_version, 128) || !/^[0-9a-f]{64}$/.test(e.content_sha256 ?? '')) fail();
    const masked = {};
    if (e.masked !== undefined && e.masked !== null) {
      if (typeof e.masked !== 'object' || Array.isArray(e.masked) || Object.keys(e.masked).length > 12) fail();
      for (const [k, v] of Object.entries(e.masked)) { if (!/^[A-Z_]{1,40}$/.test(k) || !Number.isSafeInteger(v) || v < 1) fail(); masked[k] = v; }
    }
    return { citation: e.citation, recordId: e.record_id, title: e.title, text: e.text, sourceLocation: e.source_location,
      sourceVersion: e.source_version, sourceVersionId: String(e.source_version_id ?? ''), sha256: e.content_sha256, masked };
  });
  const known = new Set(evidence.map(e => e.citation));
  let answer = null;
  if (body.answer) {
    const a = body.answer;
    if (!str(a.summary, 1500) || !Array.isArray(a.findings) || a.findings.length > 10 || !Array.isArray(a.conflicts) || a.conflicts.length > 5
      || !strList(a.gaps, 6, 300) || !strList(a.assumptions, 6, 300) || !strList(a.human_decisions, 6, 300)) fail();
    const findings = a.findings.map(f => {
      if (!f || !str(f.text, 600) || !str(f.quote, 300) || !cites(f.citations, 1, 4, known)) fail();
      // Citation integrity, re-checked here: the quote must occur in the text the provider received.
      if (!f.citations.some(c => evidence.find(e => e.citation === c).text.includes(f.quote))) fail();
      return { text: f.text, quote: f.quote, citations: f.citations };
    });
    const conflicts = a.conflicts.map(c => { if (!c || !str(c.text, 400) || !cites(c.citations, 2, 6, known)) fail(); return { text: c.text, citations: c.citations }; });
    answer = { status: a.status, summary: a.summary, findings, conflicts, gaps: a.gaps, assumptions: a.assumptions, humanDecisions: a.human_decisions };
  }
  if (status === 'answered' && (!answer || !answer.findings.length)) fail();
  // Users see the service (BRI AI) and its configuration version; provider and model stay in the restricted audit.
  const provider = body.provider && typeof body.provider === 'object'
    ? { service: str(body.provider.service, 64) ? body.provider.service : '', configVersion: str(body.provider.config_version, 64) ? body.provider.config_version : '',
        masked: body.provider.shield_masked === true } : null;
  const usage = body.usage && Number.isSafeInteger(body.usage.input_bytes) && Number.isSafeInteger(body.usage.output_bytes)
    ? { inputBytes: body.usage.input_bytes, outputBytes: body.usage.output_bytes } : null;
  return { status, generation, reason: body.reason ?? null, question: body.question, scopeId: body.scope_id,
    profile: { id: body.profile.id, version: String(body.profile.version ?? '') }, generatedAt: body.generated_at,
    answer, evidence, provider, usage, cost: typeof body.cost === 'string' && /^\d+(\.\d+)?(E-?\d+)?$/i.test(body.cost) ? body.cost : null };
}

const MASK_LABELS = { BSN: 'possible BSN', EMAIL: 'e-mail address', PHONE: 'phone number', IBAN: 'IBAN', BANK_ACCOUNT: 'bank account',
  POSTAL_ADDRESS: 'postal address', DATE_OF_BIRTH: 'date of birth', TENANT_SENSITIVE: 'organisation-sensitive term', TAX_FILE_NUMBER: 'tax file number' };
// "2 values masked (possible BSN)": the AI did not see these values, so evidence that depends on them is limited.
export function maskedSummary(masked) {
  const entries = Object.entries(masked ?? {});
  if (!entries.length) return '';
  const total = entries.reduce((n, [, v]) => n + v, 0);
  return `${total} value${total === 1 ? '' : 's'} masked before processing (${entries.map(([k, v]) => `${v} × ${MASK_LABELS[k] ?? 'sensitive value'}`).join(', ')})`;
}

// AI switched off by policy (organisation or platform) is not an error and is shown differently.
export function isAiOff(reason) {
  return reason === 'ai_disabled' || reason === 'custom_ai_unavailable';
}

export function generationLabel(generation) {
  return generation === 'external-model' ? 'AI-generated interpretation' : 'Deterministic test response — not AI';
}

// Markdown export: every untrusted string is escaped; nothing is rendered as markup.
const md = value => String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/([\\`*_{}\[\]()#+.!|~-])/g, '\\$1').replace(/\r?\n/g, ' ');
export function formatAnswerMarkdown(result, { scopeName } = {}) {
  const profile = ANSWER_PROFILES.find(p => p.id === result.profile.id);
  const L = [`# ${md(profile.name)} report`, '', `- Question: ${md(result.question)}`, `- Organisation unit: ${md(scopeName ?? result.scopeId)}`,
    `- Intelligence profile: ${md(profile.name)} v${md(result.profile.version)}`, `- Generated: ${md(result.generatedAt)}`,
    `- Method: ${md(generationLabel(result.generation))}${result.provider?.service ? ` (${md(result.provider.service)}${result.provider.configVersion ? `, configuration ${md(result.provider.configVersion)}` : ''})` : ''}`, ''];
  if (!result.answer) {
    L.push('## Outcome', '', md(REASONS[result.reason] ?? 'No answer was produced.'), '');
  } else {
    const a = result.answer;
    L.push(`## ${md(profile.report[1])}`, '', `_${md(generationLabel(result.generation))}._`, '', md(a.summary), '');
    L.push(`## ${md(profile.report[2])}`, '');
    if (!a.findings.length) L.push('- None: the evidence does not answer the question.');
    a.findings.forEach(f => L.push(`- ${md(f.text)} [${f.citations.join(', ')}]`, `  - Verified quote: “${md(f.quote)}”`));
    L.push('', `## ${md(profile.report[3])}`, '', ...(a.conflicts.length ? a.conflicts.map(c => `- ${md(c.text)} [${c.citations.join(', ')}]`) : ['- None identified in the supplied evidence.']));
    for (const [title, list] of [[profile.report[4], a.gaps], [profile.report[5], a.assumptions], [profile.report[6], a.humanDecisions]]) {
      L.push('', `## ${md(title)}`, '', ...(list.length ? list.map(x => `- ${md(x)}`) : ['- None stated.']));
    }
  }
  L.push('', '## Sources', '');
  result.evidence.forEach(e => L.push(`- ${e.citation}: ${md(e.title)} — ${md(e.sourceLocation)}, version ${md(e.sourceVersion)}, sha256 ${e.sha256}, record ${md(e.recordId)}${maskedSummary(e.masked) ? ` — ${md(maskedSummary(e.masked))}` : ''}`));
  if (!result.evidence.length) L.push('- No sources were used.');
  L.push('', '## Limitations', '', '- Only authorized, approved knowledge in the selected organisation unit was used; absence there is not absence in the organisation.',
    '- Findings are interpretations. Each quote was verified by BRI to occur in its cited source, as supplied to the AI.', '- This report supports a human decision; it is not a decision.');
  return L.join('\n') + '\n';
}

export function answerReportJson(result) {
  return { schema: 'bri.answer-report.v1', ...result };
}
