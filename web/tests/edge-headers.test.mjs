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
