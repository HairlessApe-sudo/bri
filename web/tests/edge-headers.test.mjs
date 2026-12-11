import { test } from 'node:test';
import assert from 'node:assert/strict';
import { edgeHeaders, buildBackendRequest } from '../src/lib/backend-proxy.mjs';

const token = 'e'.repeat(48);
test('edge token is sent only when configured and must be well formed', () => {
  assert.deepEqual(edgeHeaders({}), {});
  assert.deepEqual(edgeHeaders({ BRI_API_EDGE_TOKEN: token }), { 'x-bri-edge-token': token });
  assert.throws(() => edgeHeaders({ BRI_API_EDGE_TOKEN: 'short' }));
  assert.throws(() => edgeHeaders({ BRI_API_EDGE_TOKEN: 'x'.repeat(40) + '\n' }));
});

test('proxied backend requests carry the edge token next to the bearer', () => {
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', BRI_API_EDGE_TOKEN: token };
  const request = buildBackendRequest('/v1/me/tenants', new URLSearchParams(), env, { accessToken: 'abc.def.ghi' });
  assert.equal(request.headers.get('x-bri-edge-token'), token);
  assert.equal(request.headers.get('authorization'), 'Bearer abc.def.ghi');
});

test('workspace context (server render after sign-in) carries the edge token', async () => {
  const { readWorkspaceContext } = await import('../src/lib/backend-proxy.mjs');
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', BRI_API_EDGE_TOKEN: token };
  let seen;
  await readWorkspaceContext('abc.def.ghi', env, async (url, init) => { seen = { url, init }; return new Response('{}', { status: 404 }); });
  assert.equal(seen.url, 'https://api.example.test/v1/me/workspaces');
  assert.equal(seen.init.headers['x-bri-edge-token'], token);
  assert.equal(seen.init.headers.authorization, 'Bearer abc.def.ghi');
});

test('workspace admission carries the edge token', async () => {
  const { readWorkspaceAdmission } = await import('../src/lib/backend-proxy.mjs');
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', BRI_API_EDGE_TOKEN: token };
  let seen;
  await readWorkspaceAdmission('abc.def.ghi', env, async (url, init) => { seen = init; return new Response('{}', { status: 404 }); });
  assert.equal(seen.headers['x-bri-edge-token'], token);
});

// Guard: every server module that addresses the BRI API origin and fetches must send the edge token.
test('no server-side BRI API fetch without the edge token', async () => {
  const { readdirSync, readFileSync, statSync } = await import('node:fs');
  const { join } = await import('node:path');
  const files = [];
  const walk = dir => { for (const name of readdirSync(dir)) { const p = join(dir, name); statSync(p).isDirectory() ? walk(p) : /\.(m?js|tsx?)$/.test(name) && files.push(p); } };
  walk(new URL('../src', import.meta.url).pathname);
  const offenders = [];
  for (const file of files) {
    const text = readFileSync(file, 'utf8');
    if (!/BRI_API_ORIGIN|backendOrigin\(|customerLifecycleUrl|customerAdministrationUrl|buildBackendRequest/.test(text)) continue;
    // Each fetch call in such a file must be preceded (within its options) by edgeHeaders or makeBackendRequest headers.
    const calls = [...text.matchAll(/(?:await\s+)?(?:fetch|fetcher|fetchImpl)\(([\s\S]{0,400}?)\);/g)];
    for (const call of calls) {
      const body = call[1];
      if (/\/ready'/.test(body)) continue; // health endpoint is exempt by design
      if (!/edgeHeaders\(|Object\.fromEntries\(headers\)|headers: upstreamHeaders|\bheaders\b(?!:)/.test(body)) offenders.push(file + ': ' + body.slice(0, 60));
    }
  }
  assert.deepEqual(offenders, []);
});
