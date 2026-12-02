import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const source = readFileSync(new URL('../src/app/(identity)/account/page.tsx', import.meta.url), 'utf8');
function load({ mode = 'supabase', user = null, error = null, throws = false, admission = { workspace: 'platform' }, destination = '/' } = {}) {
  let calls = 0;
  const tokens = [];
  const exports = {};
  const imports = {
    'next/link': ({ children, ...props }) => React.createElement('a', props, children),
    '@/components/data-state': { PageHeading: ({ title }) => React.createElement('h1', null, title) },
    '@/lib/backend-proxy.mjs': { resolveUiAuthMode: () => mode, readWorkspaceAdmission: async () => admission },
    '@/lib/auth-flow.mjs': { readWorkspaceAuth: async () => ({ accessToken: 'exact-native-checked-bearer', destination }) },
    '@/lib/supabase/server': { createSupabaseServerClient: async () => ({ auth: { getUser: async token => { calls++; tokens.push(token); if (throws) throw Error('private upstream diagnostics'); return { data: { user }, error }; } } }) },
  };
  const code = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText;
  vm.runInNewContext(code, { exports, process: { env: {} }, require: id => imports[id] ?? require(id) });
  return { render: async () => renderToStaticMarkup(await exports.default()), calls: () => calls, tokens };
}
test('account renders only provider-verified safe identity fields', async () => {
  const page = load({ user: { id: 'provider-user', email: 'person@example.invalid', email_confirmed_at: '2026-01-01', user_metadata: { display_name: 'PRIVATE_METADATA' }, app_metadata: { role: 'PRIVATE_ROLE' }, identities: ['PRIVATE_IDENTITIES'] } });
  const html = await page.render();
  assert.equal(page.calls(), 1);
  assert.deepEqual(page.tokens, ['exact-native-checked-bearer']);
  assert.match(html, /person@example.invalid/);
  assert.match(html, /provider-user/);
  assert.doesNotMatch(html, /PRIVATE_|Account recovery|<form/);
});
test('synthetic mode never requests or fabricates provider identity', async () => {
  const page = load({ mode: 'synthetic', user: { email: 'should-not-render' } });
  assert.match(await page.render(), /Identity unavailable/);
  assert.equal(page.calls(), 0);
});
test('provider errors and absent users hide identity and diagnostics', async () => {
  for (const options of [{ user: null }, { user: { email: 'hidden@example.invalid' }, error: Error('secret') }, { throws: true }]) {
    const html = await load(options).render();
    assert.match(html, /Identity unavailable/);
    assert.doesNotMatch(html, /hidden@example|secret|private upstream/);
  }
});
test('own identity does not render when native admission or MFA fails independently of its layout', async () => {
  for (const options of [{ admission: { reason: 'account-ineligible' } }, { destination: '/auth/mfa/challenge' }]) {
    const page = load({ user: { id: 'hidden-user', email: 'hidden@example.invalid' }, ...options });
    const html = await page.render();
    assert.match(html, /Identity unavailable/);
    assert.doesNotMatch(html, /hidden-user|hidden@example/);
    assert.equal(page.calls(), 0);
  }
});
