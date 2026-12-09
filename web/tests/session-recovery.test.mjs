import test from 'node:test';
import assert from 'node:assert/strict';
import { loginRoute, briAuthFailureReason, readWorkspaceAuth } from '../src/lib/auth-flow.mjs';

import { readWorkspaceContext } from '../src/lib/backend-proxy.mjs';

const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'http://127.0.0.1:8001', NODE_ENV: 'development' };

test('temporary native verification failures offer recovery, not another password prompt', async () => {
  for (const status of [503, 304, 'timeout']) {
    let requested = false;
    const result = await readWorkspaceContext('synthetic-token', env, async (url, options) => {
      requested = true;
      assert.equal(new URL(url).pathname, '/v1/me/workspaces');
      assert.equal(options.cache, 'no-store');
      if (status === 'timeout') throw new DOMException('Timed out', 'TimeoutError');
      return new Response(null, { status });
    });
    assert.equal(requested, true);
    assert.deepEqual(result, { reason: 'auth-unavailable' });
    assert.equal(loginRoute(result.reason), '/auth/session-unavailable');
  }
});

test('temporary provider failure offers recovery without borrowing stale authorization', async () => {
  const auth = await readWorkspaceAuth({ getSession: async () => ({ error: { name: 'AuthRetryableFetchError' } }) });
  assert.deepEqual(auth, { reason: 'auth-unavailable' });
  assert.equal(loginRoute(auth.reason), '/auth/session-unavailable');
});

test('confirmed native session loss still requires sign-in', () => {
  const response = new Response(null, { status: 401, headers: { 'x-bri-auth-outcome': 'session-inactive' } });
  assert.equal(loginRoute(briAuthFailureReason(response)), '/login?reason=session-inactive');
});
