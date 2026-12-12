import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { AnswerInputError, formatAnswerMarkdown, parseAnswerResponse, parseQuestion, REASONS } from '../src/lib/ai-answers.mjs';

const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
const sha = 'a'.repeat(64);
const response = (over = {}) => ({
  status: 'answered', generation: 'external-model', reason: null, question: 'What is the INT-01 envelope?', scope_id: 'org-noordlicht-policy',
  profile: { id: 'decision-support', version: '1.1.0' }, generated_at: '2026-12-12T09:00:00+00:00',
  answer: { status: 'answered', summary: 'EUR 90000 <b>split</b>.', findings: [{ text: 'Envelope documented.', citations: ['E1'], quote: 'EUR 90000' }],
    conflicts: [{ text: 'Levels differ.', citations: ['E1', 'E2'] }], gaps: ['No PO.'], assumptions: ['Excl. VAT.'], human_decisions: ['Director decides.'] },
  evidence: [{ citation: 'E1', record_id: 'rec-1', title: 'NL-11', text: 'EUR 90000 envelope', source_location: 'nl-11.csv lines 2-4', source_version: 'v1', source_version_id: 'sv1', content_sha256: sha },
    { citation: 'E2', record_id: 'rec-2', title: 'NL-05', text: 'Board reserved EUR 90000', source_location: 'nl-05.csv', source_version: 'v1', source_version_id: 'sv2', content_sha256: sha }],
  usage: { input_bytes: 2048, output_bytes: 512 }, cost: '0.0041', provider: { service: 'BRI AI', config_version: 'bri-ai-test-1', generation: 'external-model', shield_masked: false }, ...over });

test('question input is strict', () => {
  assert.deepEqual(parseQuestion({ question: '  Which budget?  ', scope_node_id: 'org-noordlicht-policy', profile_id: 'decision-support' }),
    { question: 'Which budget?', scope_node_id: 'org-noordlicht-policy', profile_id: 'decision-support' });
  for (const bad of [{ question: 'x', scope_node_id: 'a', profile_id: 'decision-support' }, { question: 'Which?', scope_node_id: '../x', profile_id: 'decision-support' },
    { question: 'Which?', scope_node_id: 'a', profile_id: 'gpt' }, { question: 'Which?', scope_node_id: 'a', profile_id: 'decision-support', tenant: 't' }, { question: 'a'.repeat(513), scope_node_id: 'a', profile_id: 'decision-support' }])
    assert.throws(() => parseQuestion(bad), AnswerInputError);
});

test('responses are accepted only when citations resolve to supplied evidence', () => {
  const ok = parseAnswerResponse(response());
  assert.equal(ok.answer.findings[0].citations[0], 'E1');
  assert.equal(ok.provider.service, 'BRI AI');
  for (const broken of [
    response({ answer: { ...response().answer, findings: [{ text: 't', citations: ['E9'], quote: 'q' }] } }),
    response({ answer: { ...response().answer, conflicts: [{ text: 'c', citations: ['E1'] }] } }),
    response({ status: 'answered', answer: null }), response({ generation: 'gpt-4' }), response({ evidence: [{ citation: 'E1' }] }),
  ]) assert.throws(() => parseAnswerResponse(broken));
  const insufficient = parseAnswerResponse(response({ status: 'insufficient_evidence', reason: 'no_matching_evidence', answer: null, evidence: [], usage: null, cost: null, provider: null }));
  assert.equal(insufficient.answer, null);
  assert.ok(REASONS.no_matching_evidence);
});

test('Markdown report labels AI interpretation, escapes untrusted text and lists sources', () => {
  const md = formatAnswerMarkdown(parseAnswerResponse(response()), { scopeName: 'Beleidsadvies' });
  assert.match(md, /^# Decision Support report/);
  assert.match(md, /AI\\-generated interpretation/);
  assert.match(md, /&lt;b&gt;split&lt;\/b&gt;/);
  assert.match(md, /Verified quote: “EUR 90000”/);
  assert.match(md, /## Conflicts/); assert.match(md, /## Knowledge gaps/); assert.match(md, /## Human decisions/);
  assert.match(md, /E1: NL\\-11 — nl\\-11\\.csv lines 2\\-4, version v1, sha256 a{64}, record rec\\-1/);
  const det = formatAnswerMarkdown(parseAnswerResponse(response({ generation: 'deterministic' })));
  assert.match(det, /Deterministic test response — not AI/);
});

test('route: gated, same-origin, no caller identity, bounded, server-side token, response re-validated', () => {
  const route = read('app/api/intelligence/answers/route.ts');
  assert.match(route, /if \(!answersEnabled\(\)\) return reply\(404/);
  assert.match(route, /assertSameOriginMutation/); assert.match(route, /assertNoSpoofedIdentityHeaders/);
  assert.match(route, /request\.headers\.has\('authorization'\)\) return reply\(400/);
  assert.match(route, /MAX_BODY = 2048/);
  assert.match(route, /parseAnswerResponse\(JSON\.parse\(text\)\)/);
  assert.doesNotMatch(route, /openai|anthropic|OPENAI|API_KEY/);
});

test('Ask BRI never presents deterministic output as AI and keeps evidence inspectable', () => {
  const ui = read('components/ask-bri.tsx');
  assert.match(ui, /generationLabel\(result\.generation\)/);
  assert.match(ui, /href=\{`\/sources\/\$\{encodeURIComponent\(e\.recordId\)\}`\}/);
  assert.match(ui, /This answer supports a human decision; it is not a decision\./);
  assert.doesNotMatch(ui, /dangerouslySetInnerHTML/);
});

test('DEMO-13: masked values are counted per source and quotes must occur in the supplied text', async () => {
  const { parseAnswerResponse, maskedSummary, formatAnswerMarkdown } = await import('../src/lib/ai-answers.mjs');
  const ev = { citation: 'E1', record_id: 'rec-1', title: 'NL-11', text: 'Contact [BSN_REDACTED] for the 2027-03-31 envelope.', source_location: 'nl-11.csv', source_version: 'v1', source_version_id: 'sv1', content_sha256: 'a'.repeat(64), masked: { BSN: 1 } };
  const base = { question: 'Q?', scope_id: 's', generated_at: '2026-12-12T09:00:00Z', profile: { id: 'decision-support', version: '1.1.0' }, status: 'answered', generation: 'external-model', reason: null, evidence: [ev],
    answer: { status: 'answered', summary: 'S', findings: [{ text: 'T', citations: ['E1'], quote: 'Contact [BSN_REDACTED] for the 2027-03-31' }], conflicts: [], gaps: [], assumptions: [], human_decisions: [] }, provider: { provider: 'p', model: 'm', shield_masked: true }, usage: null, cost: null };
  const r = parseAnswerResponse(base);
  assert.deepEqual(r.evidence[0].masked, { BSN: 1 });
  assert.equal(maskedSummary(r.evidence[0].masked), '1 value masked before processing (1 × possible BSN)');
  assert.match(formatAnswerMarkdown(r), /possible BSN/);
  assert.throws(() => parseAnswerResponse({ ...base, answer: { ...base.answer, findings: [{ text: 'T', citations: ['E1'], quote: 'Contact 111222333' }] } }));
  assert.throws(() => parseAnswerResponse({ ...base, evidence: [{ ...ev, masked: { bsn: 'x' } }] }));
});

test('DEMO-14: users see BRI AI and its configuration, never the provider or model; AI off is not an error', async () => {
  const { parseAnswerResponse, formatAnswerMarkdown, isAiOff, REASONS } = await import('../src/lib/ai-answers.mjs');
  const ev = { citation: 'E1', record_id: 'rec-1', title: 'NL-11', text: 'Budget EUR 90000.', source_location: 'nl-11.csv', source_version: 'v1', source_version_id: 'sv1', content_sha256: 'a'.repeat(64) };
  const body = { question: 'Q?', scope_id: 's', generated_at: '2026-12-12T09:00:00Z', profile: { id: 'decision-support', version: '1.1.0' }, status: 'answered', generation: 'external-model', reason: null, evidence: [ev],
    answer: { status: 'answered', summary: 'S', findings: [{ text: 'T', citations: ['E1'], quote: 'Budget EUR 90000' }], conflicts: [], gaps: [], assumptions: [], human_decisions: [] },
    provider: { service: 'BRI AI', config_version: 'bri-ai-2026-12', generation: 'external-model', shield_masked: false, provider: 'openai', model: 'secret-model' }, usage: null, cost: '0.0032' };
  const r = parseAnswerResponse(body);
  assert.deepEqual(r.provider, { service: 'BRI AI', configVersion: 'bri-ai-2026-12', masked: false });
  const md = formatAnswerMarkdown(r);
  assert.match(md, /BRI AI, configuration bri\\-ai\\-2026\\-12/);
  assert.doesNotMatch(md + JSON.stringify(r), /secret-model|openai/);
  assert.equal(isAiOff('ai_disabled'), true);
  assert.equal(isAiOff('ai_unavailable'), false);
  assert.match(REASONS.ai_disabled, /turned off for your organisation/);
  assert.match(REASONS.custom_ai_unavailable, /does not switch to BRI AI/);
});
