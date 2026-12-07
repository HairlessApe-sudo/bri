import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const fixture = JSON.parse(readFileSync(new URL('../src/lib/demo-fixtures.json', import.meta.url), 'utf8'));

test('isolated municipal scenario has consistent scope, provenance and account-level reviewers', () => {
  const nodes = new Map(fixture.nodes.map(n => [n.id, n]));
  assert.equal(nodes.size, fixture.nodes.length);
  assert.equal(fixture.nodes.filter(n => n.parentId === null).length, 1);
  for (const n of fixture.nodes) {
    if (n.parentId) assert.ok(nodes.has(n.parentId));
    const seen = new Set([n.id]);
    let p = n.parentId;
    while (p) { assert.ok(!seen.has(p)); seen.add(p); p = nodes.get(p).parentId; }
  }
  assert.equal(new Set(fixture.records.map(r => r.id)).size, fixture.records.length);
  for (const r of fixture.records) {
    assert.ok(nodes.has(r.nodeId));
    assert.ok(fixture.classifications.includes(r.classification));
    assert.notEqual(r.author, r.reviewer);
    assert.ok(['CSV','XLSX'].includes(r.format));
    assert.ok(r.source && r.location && r.version);
    for (const excerpt of r.evidence) assert.ok(r.content.includes(excerpt));
    for (const h of r.history) assert.ok(Number.isFinite(Date.parse(h.date)));
    if (r.status === 'Pending review') assert.ok(!r.history.some(h => h.action === 'Published'));
  }
});

test('preview components never fetch protected APIs or initialise Auth clients', () => {
  for (const file of ['demo-dashboard.tsx','demo-organisation.tsx','demo-administration.tsx']) {
    const text=readFileSync(new URL('../src/components/'+file,import.meta.url),'utf8');
    assert.doesNotMatch(text,/fetch\(|createSupabase|useRemote\(|\/api\/bri/);
  }
});

test('real organisation selection uses independent exact-node API and record provenance remains accessible', () => {
  const org=readFileSync(new URL('../src/app/(authenticated)/(workspace)/(customer)/organization/page.tsx',import.meta.url),'utf8');
  assert.match(org,/organizations\/nodes\/\$\{encodeURIComponent\(selectedId\)\}/);
  const detail=readFileSync(new URL('../src/components/knowledge-detail-view.tsx',import.meta.url),'utf8');
  assert.match(detail,/<details/);
  assert.match(detail,/<SourceProvenance source=\{data\}/);
});
