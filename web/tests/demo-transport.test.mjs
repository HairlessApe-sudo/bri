import test from 'node:test';
import assert from 'node:assert/strict';
import { buildBackendRequest } from '../src/lib/backend-proxy.mjs';

test('local Supabase development permits only loopback HTTP; deployments retain HTTPS', () => {
  const local = { BRI_UI_AUTH_MODE: 'supabase', NODE_ENV: 'development', BRI_API_ORIGIN: 'http://127.0.0.1:8000' };
  const request = env => buildBackendRequest('/v1/me/tenants', new URLSearchParams(), env, { method: 'GET', accessToken: 'signed.session' });
  assert.equal(request(local).url, 'http://127.0.0.1:8000/v1/me/tenants');
  for (const env of [
    { ...local, NODE_ENV: 'production' },
    { ...local, VERCEL: '1' },
    { ...local, BRI_API_ORIGIN: 'http://api.example.test' },
    { ...local, BRI_API_ORIGIN: 'http://127.0.0.1:8000@api.example.test' },
  ]) assert.throws(() => request(env));
});
