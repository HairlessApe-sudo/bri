import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import ts from 'typescript';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

registerHooks({
  resolve(specifier, context, next) {
    if (specifier === 'next/link') return { url: 'data:text/javascript,export default function Link(p) { return globalThis.knowledgeCreateElement("a",p); }', shortCircuit: true };
    if (specifier.startsWith('@/')) return next(new URL(`../src/${specifier.slice(2)}${specifier.endsWith('.mjs') ? '' : '.tsx'}`, import.meta.url).href, context);
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url.endsWith('/data-state.tsx')) return { format: 'module', source: `import React from 'react'; export const useRemote = globalThis.knowledgeRemote; export const PageHeading = p => React.createElement('h1',null,p.title); export const StateMessage = p => p.error ? React.createElement('p', {role:'alert'},p.error.message) : p.loading ? 'Loading' : p.children;`, shortCircuit: true };
    if (!url.endsWith('.tsx')) return next(url, context);
    return { format: 'module', source: ts.transpileModule(readFileSync(new URL(url), 'utf8'), { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext } }).outputText, shortCircuit: true };
  },
});
globalThis.knowledgeCreateElement = createElement;
const requests = [];
let denied = false;
globalThis.knowledgeRemote = path => {
  requests.push(path);
  return { loading: false, error: denied ? new Error('Access denied') : null, data: path?.endsWith('/structure') ? { nodes: [{node_id:'exact-node',display_name:'Authorized team'}], relationships: [] } : path?.endsWith('/knowledge') ? [{ record_id:'record-1',title:'Real approved title',content:'approved excerpt',validation_state:'validated',scope_id:'exact-node',source_version:'v1' }] : null };
};
const { KnowledgeDetailView } = await import('../src/components/knowledge-detail-view.tsx');
test('approved record detail exposes its legacy content digest for provenance follow-through', () => {
  const html = renderToStaticMarkup(createElement(KnowledgeDetailView, { recordId: 'approved', remote: { loading: false, error: null, data: {
    record_id: 'approved', title: 'Approved', validation_state: 'approved', scope_id: 'exact', content: 'Evidence', content_sha256: 'a'.repeat(64),
  } } }));
  assert.match(html, /Content SHA-256/);
  assert.match(html, /a{64}/);
  assert.doesNotMatch(html, /configured development identity/);
});
const { ProtectedKnowledgeWorkspace } = await import('../src/components/protected-knowledge-workspace.tsx');
test('real workspace offers exact server nodes and truthful held workflow availability, without probing proposals or unified routes', () => {
  const html = renderToStaticMarkup(createElement(ProtectedKnowledgeWorkspace, {apiBase:'/api/bri/v1'}));
  assert.match(html,/Authorized team/);
  assert.match(html,/Real approved title/);
  assert.match(html,/Submission/);
  assert.match(html,/0035/);
  assert.match(html,/A19.3/);
  assert.match(html,/proposals/);
  assert.deepEqual(requests.filter(Boolean).sort(), ['/api/bri/v1/knowledge','/api/bri/v1/organizations/structure']);
});
test('a denied dependency hides protected records rather than supplying preview data', () => {
  denied = true;
  const html = renderToStaticMarkup(createElement(ProtectedKnowledgeWorkspace, {apiBase:'/api/bri/v1'}));
  assert.match(html,/Access denied/);
  assert.doesNotMatch(html,/Real approved title|approved excerpt|Authorized team/);
});
