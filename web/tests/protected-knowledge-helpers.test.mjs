import test from 'node:test';
import assert from 'node:assert/strict';
import { filterRecords, highlightSegments, scopeLabels, searchStatusInfo, formatSearchEvidenceMarkdown } from '../src/lib/protected-knowledge.mjs';

test('every server evidence status has a plain-language, non-inferring explanation', () => {
  for (const status of ['supported', 'conflicting', 'outdated', 'insufficient']) {
    const info = searchStatusInfo(status);
    assert.ok(info.label && info.explanation, status);
  }
  assert.match(searchStatusInfo('insufficient').explanation, /does not infer/);
  assert.match(searchStatusInfo('conflicting').explanation, /does not choose/);
  assert.equal(searchStatusInfo('something-new').label, 'Unrecognised result status');
});

test('highlighting returns plain segments only and never interprets markup', () => {
  const parts = highlightSegments('<b>Vergunning</b> termijn is 8 weken', 'vergunning termijn');
  assert.equal(parts.map(p => p.text).join(''), '<b>Vergunning</b> termijn is 8 weken');
  assert.deepEqual(parts.filter(p => p.match).map(p => p.text), ['Vergunning', 'termijn']);
  assert.deepEqual(highlightSegments('abc', ''), [{ text: 'abc', match: false }]);
  assert.deepEqual(highlightSegments('a.b', '.*'), [{ text: 'a.b', match: false }]);
});

test('scope names and record filtering are display-only over authorized data', () => {
  const labels = scopeLabels({ nodes: [{ node_id: 'n1', display_name: 'Publieksteam' }] });
  assert.equal(labels.get('n1'), 'Publieksteam');
  const records = [{ title: 'Parkeervergunning', content: 'x' }, { title: 'Subsidie', content: 'voorwaarden' }];
  assert.equal(filterRecords(records, '').length, 2);
  assert.deepEqual(filterRecords(records, 'VOORWAARDEN').map(r => r.title), ['Subsidie']);
});

test('evidence export states the evidence status in plain language', () => {
  const md = formatSearchEvidenceMarkdown({ query: 'x', search: { status: 'conflicting', answer: null, citations: [] }, exportedAt: 't' });
  assert.match(md, /Conflicting evidence/);
});
