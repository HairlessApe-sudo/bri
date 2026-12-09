import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
function render(status) {
  const exports = {};
  const source = readFileSync(new URL('../src/components/platform-workspace.tsx', import.meta.url), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS } }).outputText;
  vm.runInNewContext(code, { exports, require });
  return renderToStaticMarkup(React.createElement(exports.PlatformWorkspace, { status }));
}

test('platform setup describes account-level quorum and no customer knowledge authority', () => {
  const html = render({ activation: 'not-activated', eligibility: 'below-floor' });
  assert.match(html, /administrator accounts/);
  assert.match(html, /same person/);
  assert.match(html, /does not grant customer knowledge access/);
  assert.doesNotMatch(html, /two independent people|verified humans|activate-tenant|<form/);
});

test('platform meeting the account floor is never reported as customer operation approval', () => {
  const html = render({ activation: 'activated', eligibility: 'meets-floor' });
  assert.match(html, /Meeting the eligibility floor does not grant tenant permissions or approve an operation/);
  assert.match(html, /customer creation and activation are not enabled/);
  assert.doesNotMatch(html, /href="\/(?:knowledge|users)|<button/);
});
