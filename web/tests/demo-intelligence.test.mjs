import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { filterEvidence, createEvidenceReport, reportText, intelligenceProfiles } from '../src/lib/demo-intelligence.mjs';
const { records, nodes } = JSON.parse(readFileSync(new URL('../src/lib/demo-fixtures.json', import.meta.url)));

test('published evidence only, exact subtree scope and explicit selection intersect', () => {
  assert.deepEqual(filterEvidence(records, nodes, { scope: 'information' }).map(r => r.id), ['information-policy', 'retention-guidance']);
  assert.deepEqual(filterEvidence(records, nodes, { selectedIds: ['software-request', 'metadata-correction'] }), []);
  assert.deepEqual(filterEvidence(records, nodes, { selectedIds: [] }), []);
  assert.deepEqual(filterEvidence(records, nodes, { scope: 'unknown' }), []);
  assert.deepEqual(filterEvidence(records, nodes, { search: 'HANDOVER' }).map(r => r.id), ['resident-intake']);
});

test('all profiles create deterministic verbatim evidence with provenance, never invented answers', () => {
  for (const profile of intelligenceProfiles) {
    const options = { profile: profile.id, question: 'software purchase authorized', scope: 'all', selectedIds: records.map(r => r.id) };
    const report = createEvidenceReport(records, nodes, options);
    assert.deepEqual(report, createEvidenceReport(records, nodes, options));
    assert.equal(report.title, profile.framing);
    assert.ok(report.evidence.length > 0);
    for (const item of report.evidence) {
      const source = records.find(r => r.id === item.id);
      assert.equal(source.status, 'Published');
      assert.ok(source.evidence.includes(item.snippet));
      assert.equal(item.source, source.source);
      assert.equal(item.version, source.version);
      assert.equal(item.location, source.location);
      assert.equal(item.title, source.title);
      assert.deepEqual(Object.keys(item).sort(), ['href', 'id', 'location', 'matchedTerms', 'score', 'snippet', 'source', 'title', 'version'].sort());
      assert.equal(item.href, `/preview/knowledge?record=${source.id}`);
    }
    assert.match(reportText(report), /Illustrative deterministic report/);
    assert.match(reportText(report), /No purchase was authorized/);
    assert.doesNotMatch(reportText(report), /purchase is approved|projected savings/i);
  }
});

test('no-match, empty selection and invalid input never fabricate evidence', () => {
  assert.equal(createEvidenceReport(records, nodes, { question: 'and the for are' }).evidence.length, 0);
  assert.equal(createEvidenceReport(records, nodes, { question: 'quuxxyz' }).evidence.length, 0);
  assert.equal(createEvidenceReport(records, nodes, { question: 'software', selectedIds: [] }).evidence.length, 0);
  assert.throws(() => createEvidenceReport(records, nodes, { question: '   ' }), /question/i);
  assert.throws(() => createEvidenceReport(records, nodes, { question: 'a'.repeat(1001) }), /1000/);
  assert.throws(() => createEvidenceReport(records, nodes, { question: 'software', profile: 'made-up' }), /profile/i);
});
