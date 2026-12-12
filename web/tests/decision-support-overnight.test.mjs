import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { profiles, createBrief, loadBrief, briefSummary, formatBriefMarkdown } from '../src/lib/protected-intelligence.mjs';

const record = { record_id: 'r1', scope_id: 'team', validation_state: 'approved', source_id: 's1', source_version_id: 'sv1', source_version: 'v1', extraction_id: 'e1', content_sha256: 'a'.repeat(64), source_location: 'row 2', title: 'Budget note', content: 'The budget risk depends on the vendor.' };
const citation = { ...record, excerpt: record.content };
const structure = { nodes: [{ node_id: 'team', display_name: 'Team' }] };

test('summary counts and lists captured evidence without interpreting or recommending', () => {
  const brief = createBrief({ profileId: profiles[0].id, question: 'Q', scopeId: 'team', structure, records: [record], citations: [citation] });
  const summary = briefSummary(brief);
  assert.equal(summary.citations, 1);
  assert.equal(summary.sources, 1);
  assert.deepEqual(summary.covered, ['Cost', 'Risk', 'Dependencies']);
  assert.deepEqual(summary.gaps, ['Options']);
  assert.doesNotMatch(summary.headline, /recommend|should|best|conclude/i);
  const empty = briefSummary(createBrief({ profileId: profiles[0].id, question: 'Q', scopeId: 'team', structure, records: [], citations: [] }));
  assert.match(empty.headline, /information gap/);
  assert.match(formatBriefMarkdown(brief), /Summary of captured evidence/);
});

test('parallel load still fails closed on any denial and keeps follow-through re-reads', async () => {
  let reads = 0;
  const denied = Object.assign(new Error('denied'), { status: 403 });
  const base = path => path.endsWith('/structure') ? structure : path.endsWith('/knowledge') ? [record] : path.includes('/search?') ? { status: 'supported', citations: [citation] } : record;
  const brief = await loadBrief({ profileId: profiles[0].id, question: 'budget', scopeId: 'team', read: async path => { reads += 1; return base(path); } });
  assert.equal(brief.searchStatus, 'supported');
  assert.equal(reads, 3 + 1 + 1 + 1, 'structure/list/search, detail, re-read, final structure');
  for (const deny of ['/organizations/structure', '/knowledge', '/knowledge/search', '/knowledge/r1']) {
    await assert.rejects(loadBrief({ profileId: profiles[0].id, question: 'budget', scopeId: 'team', read: async path => { if (path.startsWith(deny) && (deny !== '/knowledge' || path === '/knowledge')) throw denied; return base(path); } }), e => e === denied, deny);
  }
});

test('decision support view labels deterministic output, offers no AI or recommendation control', () => {
  const source = readFileSync(new URL('../src/components/protected-intelligence-workspace.tsx', import.meta.url), 'utf8');
  assert.match(source, /Deterministic · not AI/);
  assert.match(source, /does not generate a recommendation/);
  // DEMO-12: AI questions live in the separate Ask BRI panel, gated and labelled there.
  const ask = readFileSync(new URL('../src/components/ask-bri.tsx', import.meta.url), 'utf8');
  assert.match(ask, /awaiting approval of an AI provider/);
  assert.match(ask, /Test mode · not AI/);
  assert.doesNotMatch(source, /fetch\([^)]*(openai|anthropic|gateway)/i);
});
