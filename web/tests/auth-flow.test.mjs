import test from 'node:test';
import assert from 'node:assert/strict';
import * as authFlow from '../src/lib/auth-flow.mjs';
import { buildRecoveryCallbackUrl, completeBriAuth, resolveMfaRoute } from '../src/lib/auth-flow.mjs';
import * as backendProxy from '../src/lib/backend-proxy.mjs';

test('provider password and MFA throttling have safe distinct feedback', () => {
  for (const operation of ['password', 'mfa']) {
    assert.equal(authFlow.providerFailureReason({ status: 429, message: 'PRIVATE' }, operation), 'rate-limited');
    assert.equal(authFlow.providerFailureReason({ code: 'over_request_rate_limit' }, operation), 'rate-limited');
  }
  assert.match(authFlow.authNotice('rate-limited'), /wait/i);
  assert.match(authFlow.authNotice('account-ineligible'), /assign or restore/i);
});

const hostedConfig = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://bri-api.example.test' };

test('workspace entry sends the exact cookie bearer and admits only the explicit role contract', async () => {
  const role = await backendProxy.readWorkspaceAdmission('synthetic.cookie.token', hostedConfig, async (url, options) => {
    assert.equal(url, 'https://bri-api.example.test/v1/me/workspace');
    assert.deepEqual(options.headers, { authorization: 'Bearer synthetic.cookie.token' });
    assert.equal(options.method, 'GET');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.redirect, 'manual');
    assert.ok(options.signal instanceof AbortSignal);
    return Response.json({ workspace: 'platform', noordlicht: { activation: 'activated', eligibility: 'below-floor' } });
  });
  assert.deepEqual(role, { workspace: 'platform', noordlicht: { activation: 'activated', eligibility: 'below-floor' } });
  assert.deepEqual(await backendProxy.readWorkspaceAdmission('x', hostedConfig, async () => Response.json({ workspace: 'customer' })),
    { workspace: 'customer' });
  assert.throws(() => backendProxy.buildBackendRequest('/v1/me/workspace', new URLSearchParams(), hostedConfig, { accessToken: 'x' }), { status: 404 });
});

test('workspace and browser feedback require a typed outcome, never upstream diagnostics', async () => {
  for (const [status, reason, expected] of [
    [401, null, 'sign-in-not-verified'], [401, 'mfa-required', 'mfa-required'],
    [401, 'session-inactive', 'session-inactive'], [401, 'account-ineligible', 'sign-in-not-verified'],
    [403, 'account-ineligible', 'account-ineligible'], [403, 'no-tenant-access', 'no-tenant-access'],
    [403, null, 'access-not-confirmed'], [503, 'session-inactive', 'auth-unavailable'], [302, null, 'auth-unavailable'],
  ]) {
    const result = await backendProxy.readWorkspaceAdmission('token', hostedConfig,
      async () => new Response('UPSTREAM DIAGNOSTIC', { status, headers: reason ? { 'x-bri-auth-outcome': reason } : {} }));
    assert.deepEqual(result, { reason: expected });
    assert.ok(!authFlow.authNotice(expected).includes('UPSTREAM DIAGNOSTIC'));
  }
  assert.notEqual(authFlow.authNotice('sign-in-not-verified'), authFlow.authNotice('session-inactive'));
  assert.notEqual(authFlow.authNotice('account-ineligible'), authFlow.authNotice('no-tenant-access'));
  assert.equal(authFlow.providerFailureReason({ code: 'invalid_credentials' }, 'password'), 'invalid-credentials');
  assert.equal(authFlow.providerFailureReason({ status: 401, message: 'invalid credentials' }, 'password'), 'sign-in-not-verified');
  assert.equal(authFlow.providerFailureReason({ code: 'mfa_verification_failed' }, 'mfa'), 'mfa-required');
  assert.equal(authFlow.providerFailureReason({ status: 503 }, 'password'), 'auth-unavailable');
});

test('workspace separates no session, provider failure, and an expired provider session', async () => {
  const auth = (error) => ({ getSession: async () => ({ data: { session: null }, error }) });
  assert.deepEqual(await authFlow.readWorkspaceAuth(auth(null)), { reason: 'signed-out' });
  assert.deepEqual(await authFlow.readWorkspaceAuth(auth({ name: 'AuthRetryableFetchError' })), { reason: 'auth-unavailable' });
  assert.deepEqual(await authFlow.readWorkspaceAuth(auth({ code: 'refresh_token_not_found' })), { reason: 'session-inactive' });
  const verified = {
    getSession: async () => ({ data: { session: { access_token: 'signed.token' } }, error: null }),
    getClaims: async (token) => {
      assert.equal(token, 'signed.token');
      return { data: { claims: { sub: 'verified', role: 'authenticated', aal: 'aal2' } } };
    },
    mfa: { listFactors: async () => ({ data: { totp: [{ status: 'verified' }] } }) },
  };
  assert.deepEqual(await authFlow.readWorkspaceAuth(verified), { accessToken: 'signed.token', destination: '/workspace' });
  assert.deepEqual(await authFlow.readWorkspaceAuth({ ...verified, mfa: { listFactors: async () => ({ data: { totp: [] } }) } }),
    { accessToken: 'signed.token', destination: '/auth/mfa/enroll' });
});

test('workspace rejects malformed, injected or oversized success and transport failures', async () => {
  for (const fetchImpl of [
    async () => new Response('unrelated HTML'),
    async () => Response.json({ tenant_ids: [] }),
    async () => Response.json({ workspace: 'customer', content: [] }),
    async () => Response.json({ workspace: 'platform', noordlicht: { activation: 'activated', eligibility: 'unknown' } }),
    async () => new Response(' '.repeat(1200) + JSON.stringify({ workspace: 'customer' })),
    async () => { throw new Error('network unavailable'); },
  ]) assert.deepEqual(await backendProxy.readWorkspaceAdmission('token', hostedConfig, fetchImpl), { reason: 'auth-unavailable' });
});

test('routes an AAL1 session with an enrolled TOTP factor to a challenge', () => {
  assert.equal(resolveMfaRoute({ currentLevel: 'aal1', nextLevel: 'aal2', hasVerifiedTotp: true }), '/auth/mfa/challenge');
});

test('routes a session without a verified TOTP factor to enrollment', () => {
  assert.equal(resolveMfaRoute({ currentLevel: 'aal1', nextLevel: 'aal1', hasVerifiedTotp: false }), '/auth/mfa/enroll');
});

test('builds only a fixed password-recovery callback on the configured app origin', () => {
  assert.equal(
    buildRecoveryCallbackUrl({ BRI_WEB_ORIGIN: 'https://bri.example.test', NODE_ENV: 'production' }),
    'https://bri.example.test/auth/callback?next=%2Fauth%2Fupdate-password',
  );
  assert.equal(
    buildRecoveryCallbackUrl({ NODE_ENV: 'development' }),
    'http://127.0.0.1:3000/auth/callback?next=%2Fauth%2Fupdate-password',
  );
});

test('rejects unsafe or missing hosted password-recovery origins', () => {
  for (const env of [
    { NODE_ENV: 'production' },
    { BRI_WEB_ORIGIN: 'http://bri.example.test', NODE_ENV: 'production' },
    { BRI_WEB_ORIGIN: 'https://bri.example.test/other', NODE_ENV: 'production' },
    { BRI_WEB_ORIGIN: 'https://user:pass@bri.example.test', NODE_ENV: 'production' },
  ]) assert.throws(() => buildRecoveryCallbackUrl(env));
});

test('starts the BRI session only after current AAL2 and verified TOTP are established', async () => {
  let starts = 0;
  const startSession = async () => { starts += 1; };
  const challenge = await completeBriAuth({
    currentLevel: 'aal1', nextLevel: 'aal2', hasVerifiedTotp: true, startSession,
  });
  assert.equal(challenge, '/auth/mfa/challenge');
  assert.equal(starts, 0);

  const admitted = await completeBriAuth({
    currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession,
  });
  assert.equal(admitted, '/workspace');
  assert.equal(starts, 1);
});
test('admits only a current AAL2 session into the workspace', () => {
  assert.equal(resolveMfaRoute({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true }), '/workspace');
  assert.equal(resolveMfaRoute({ currentLevel: 'aal2', nextLevel: 'aal1', hasVerifiedTotp: false }), '/auth/mfa/enroll');
});

test('verified aal2 TOTP session skips the duplicate provider factor lookup; anything weaker still checks', async () => {
  let lookups = 0;
  const auth = claims => ({
    getSession: async () => ({ data: { session: { access_token: 'signed.token' } }, error: null }),
    getClaims: async () => ({ data: { claims: { sub: 'verified', role: 'authenticated', ...claims } } }),
    mfa: { listFactors: async () => { lookups += 1; return { data: { totp: [{ status: 'verified' }] } }; } },
  });
  assert.deepEqual(await authFlow.readWorkspaceAuth(auth({ aal: 'aal2', amr: [{ method: 'password' }, { method: 'totp' }] })), { accessToken: 'signed.token', destination: '/workspace' });
  assert.equal(lookups, 0);
  for (const claims of [{ aal: 'aal1', amr: [{ method: 'totp' }] }, { aal: 'aal2', amr: [{ method: 'password' }] }, { aal: 'aal2' }, { aal: 'aal2', amr: 'totp' }]) {
    await authFlow.readWorkspaceAuth(auth(claims));
  }
  assert.equal(lookups, 4);
  assert.equal(authFlow.hasVerifiedTotpSession({ aal: 'aal2', amr: [null, { method: 'mfa/totp' }] }), true);
});
