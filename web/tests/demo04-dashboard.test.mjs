import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

function renderDashboard({ failed = false } = {}) {
  const source = readFileSync(new URL('../src/components/operational-dashboard.tsx', import.meta.url), 'utf8');
  const paths = [];
  const imports = {
    'next/link': ({ children, ...props }) => React.createElement('a', props, children),
    '@/components/data-state': {
      useRemote: path => { paths.push(path); return { data: null, loading: !failed, error: failed ? new Error('Connection unavailable') : null }; },
      PageHeading: ({ title }) => React.createElement('h1', null, title),
      StateMessage: ({ error, loading, children }) => React.createElement('div', null, error ? 'Could not load this information' : loading ? 'Loading' : children),
    },
  };
  const exports = {};
  const code = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText;
  vm.runInNewContext(code, { exports, require: id => imports[id] ?? require(id) });
  return { html: renderToStaticMarkup(React.createElement(exports.default)), paths };
}

test('dashboard provides real workflow deep links without additional data enumeration', () => {
  const { html, paths } = renderDashboard();
  for (const href of ['/organization', '/knowledge?view=submit', '/knowledge?view=reviews', '/intelligence']) {
    assert.ok(html.includes(`href="${href.replaceAll('&', '&amp;')}"`), href);
  }
  assert.match(html, /Start a workflow/);
  assert.deepEqual(paths, ['/api/bri/health', '/api/bri/v1/organizations/structure', '/api/bri/v1/knowledge']);
});

test('dashboard outages preserve useful navigation without inventing operational results', () => {
  const { html } = renderDashboard({ failed: true });
  assert.match(html, /API unavailable/);
  assert.match(html, /Could not load this information/);
  assert.match(html, /href="\/intelligence"/);
  assert.doesNotMatch(html, /fictional municipality|Completed reports|0 accessible records|0 authorised nodes/);
});
