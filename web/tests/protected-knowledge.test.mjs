import test from 'node:test';
import assert from 'node:assert/strict';
import { selectKnowledgeScope } from '../src/lib/protected-knowledge.mjs';

test('exact authorized nodes bound records and citations without parent expansion or generated answers', () => {
  const records = [{ record_id: 'a', scope_id: 'child' }, { record_id: 'b', scope_id: 'parent' }];
  const result = selectKnowledgeScope({ nodes: [{ node_id: 'child' }, { node_id: 'parent' }] }, records,
    { status: 'supported', answer: 'answer from both scopes', citations: [{ record_id: 'a' }, { record_id: 'b' }] }, 'parent');
  assert.deepEqual(result.records, [records[1]]);
  assert.deepEqual(result.search.citations, [{ record_id: 'b' }]);
  assert.equal(result.search.answer, null);
});

test('unknown scopes fail closed rather than falling back to all records', () => {
  assert.throws(() => selectKnowledgeScope({ nodes: [{ node_id: 'a' }] }, [], null, 'unauthorized'), /authorized/);
});

test('unscoped legacy search preserves server status and answer', () => {
  const search = { status: 'insufficient', answer: null, citations: [] };
  assert.equal(selectKnowledgeScope({ nodes: [] }, [], search, '').search, search);
});
