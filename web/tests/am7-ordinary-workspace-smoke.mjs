// Run against a built ordinary Next app in a private loopback-only namespace.
// Pass paths to a throwaway local TLS key and certificate with IP SAN 127.0.0.1;
// trust that certificate using NODE_EXTRA_CA_CERTS, not a global TLS override.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { generateKeyPairSync, randomUUID, sign } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:https';
import { createServer as createTcpServer } from 'node:net';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import { createServerClient, serializeCookieHeader } from '@supabase/ssr';

const [keyFile, certFile] = process.argv.slice(2);
assert.ok(keyFile && certFile && process.env.NODE_EXTRA_CA_CERTS === certFile);
const ip = '127.0.0.1';
const uid = randomUUID();
const sid = randomUUID();
const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const header = { alg: 'RS256', typ: 'JWT', kid: 'ordinary-workspace-test' };
const jwk = { ...publicKey.export({ format: 'jwk' }), ...header, use: 'sig' };
const publishableKey = 'sb_publishable_offline_fixture';
const user = { id: uid, aud: 'authenticated', role: 'authenticated', factors: [
  { id: randomUUID(), factor_type: 'totp', status: 'verified' },
] };
let providerUnavailable = false;
let backendStatus = 200;
let backendOutcome;
let workspace = { workspace: 'platform', noordlicht: { activation: 'activated', eligibility: 'below-floor' } };
const observed = [];
const backend = createServer({ key: readFileSync(keyFile), cert: readFileSync(certFile) }, (req, res) => {
  res.setHeader('content-type', 'application/json');
  if (req.url === '/auth/v1/.well-known/jwks.json') return res.end(JSON.stringify({ keys: [jwk] }));
  if (req.url === '/auth/v1/token?grant_type=password') {
    req.resume();
    return res.end(JSON.stringify({ access_token: currentToken, refresh_token: 'offline-refresh-token',
      token_type: 'bearer', expires_in: 600, user }));
  }
  if (req.url === '/auth/v1/user') {
    if (providerUnavailable) {
      res.statusCode = 503;
      return res.end(JSON.stringify({ msg: 'PROVIDER_DIAGNOSTIC' }));
    }
    if (req.headers.authorization === `Bearer ${currentToken}`) return res.end(JSON.stringify(user));
    res.statusCode = 401;
    return res.end('{}');
  }
  if (req.url === '/v1/me/workspace' || req.url === '/v1/auth/session') {
    observed.push({ url: req.url, method: req.method, bearer: req.headers.authorization });
    res.statusCode = backendStatus;
    if (backendOutcome) res.setHeader('x-bri-auth-outcome', backendOutcome);
    return res.end(JSON.stringify(backendStatus === 200 ? workspace : backendStatus === 201
      ? { status: 'active', expires_at: new Date(Date.now() + 60000).toISOString() } : { detail: 'BACKEND_DIAGNOSTIC' }));
  }
  res.statusCode = 404;
  res.end('{}');
});
// NEXT_PUBLIC_* values are build-time settings. An isolated fixture can pin
// this port and build with the same public origin before starting the smoke.
const providerPort = Number(process.env.BRI_SMOKE_PROVIDER_PORT ?? 0);
assert.ok(Number.isInteger(providerPort) && providerPort >= 0 && providerPort <= 65535);
const bound = new Promise((resolve, reject) => backend.listen(providerPort, ip, resolve).once('error', reject));
await bound;
const origin = `https://${ip}:${backend.address().port}`;
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
const tokenFor = aal => {
  const now = Math.floor(Date.now() / 1000);
  const payload = { iss: `${origin}/auth/v1`, aud: 'authenticated', role: 'authenticated', sub: uid,
    session_id: sid, aal, iat: now, exp: now + 600 };
  const input = `${encode(header)}.${encode(payload)}`;
  return `${input}.${sign('RSA-SHA256', Buffer.from(input), privateKey).toString('base64url')}`;
};
let currentToken = tokenFor('aal2');
async function signedCookie() {
  const batch = [];
  const client = createServerClient(origin, publishableKey, {
    cookies: { getAll: () => [], setAll: cookies => batch.push(...cookies) },
  });
  const result = await client.auth.signInWithPassword({ email: 'offline@example.test', password: 'fixture-only' });
  assert.equal(result.error, null);
  return batch.filter(({ value }) => value).map(({ name, value }) => serializeCookieHeader(name, value).split(';')[0]).join('; ');
}
const reserve = createTcpServer();
await new Promise((resolve, reject) => reserve.listen(0, ip, resolve).once('error', reject));
const port = reserve.address().port;
await new Promise(resolve => reserve.close(resolve));
// Next standalone canonicalizes IPv4 loopback to localhost in request.url.
const ui = `http://localhost:${port}`;
const child = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '--hostname', ip, '--port', String(port)], {
  env: { ...process.env, NEXT_TELEMETRY_DISABLED: '1', BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: origin,
    NEXT_PUBLIC_SUPABASE_URL: origin, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: publishableKey },
  stdio: ['ignore', 'ignore', 'ignore'],
});
try {
  for (let i = 0; ; ++i) {
    if (child.exitCode !== null || i >= 120) throw new Error('Private ordinary Next app did not start');
    try { await fetch(`${ui}/login`, { signal: AbortSignal.timeout(1000) }); break; } catch { await delay(100); }
  }
  const get = (path, cookie = '') => fetch(ui + path, { headers: { cookie }, redirect: 'manual', signal: AbortSignal.timeout(12000) });
  async function redirects(path, cookie, destination) {
    const response = await get(path, cookie);
    assert.equal(response.status, 307);
    assert.equal(response.headers.get('location'), destination);
    assert.doesNotMatch(await response.text(), /PROVIDER_DIAGNOSTIC|BACKEND_DIAGNOSTIC/);
  }
  await redirects('/', '', '/login');
  await redirects('/auth/mfa/challenge', '', '/login');
  assert.equal(observed.length, 0);
  const cookie = await signedCookie();
  for (const path of ['/', '/knowledge', '/users']) {
    const response = await get(path, cookie);
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.match(html, /<h1>Platform workspace<\/h1>/);
    assert.match(html, /Fewer than two eligible administrators/);
    assert.match(html, /Restricted CLI operations/);
    assert.match(html, />Sign out</);
    assert.doesNotMatch(html, /href="\/(organization|knowledge|users)"|Organisation intelligence/);
  }
  assert.deepEqual(observed, Array.from({ length: 3 }, () => ({ url: '/v1/me/workspace', method: 'GET', bearer: `Bearer ${currentToken}` })));
  const account = await get('/account', cookie);
  assert.equal(account.status, 200);
  const accountHtml = await account.text();
  assert.match(accountHtml, /<h1>Account<\/h1>/);
  assert.match(accountHtml, new RegExp(uid));
  assert.doesNotMatch(accountHtml, /<h1>Platform workspace<\/h1>|href="\/(organization|knowledge|users)"/);
  backendStatus = 403;
  backendOutcome = 'account-ineligible';
  await redirects('/account', cookie, '/login?reason=account-ineligible');
  backendStatus = 200;
  backendOutcome = undefined;
  assert.equal((await get('/api/bri/v1/me/workspace', cookie)).status, 404);
  workspace = { workspace: 'customer' };
  assert.match(await (await get('/', cookie)).text(), /<h1>Dashboard<\/h1>/);
  assert.match(await (await get('/account', cookie)).text(), new RegExp(uid));
  for (const [status, outcome, reason] of [[401, undefined, 'sign-in-not-verified'], [401, 'session-inactive', 'session-inactive'],
    [403, 'account-ineligible', 'account-ineligible'], [403, 'no-tenant-access', 'no-tenant-access'], [503, undefined, 'auth-unavailable']]) {
    backendStatus = status;
    backendOutcome = outcome;
    await redirects('/', cookie, `/login?reason=${reason}`);
  }
  backendStatus = 401;
  backendOutcome = 'mfa-required';
  const startSession = (body) => fetch(`${ui}/api/bri/v1/auth/session`, { method: 'POST', headers: { origin: ui, cookie },
    body, redirect: 'manual', signal: AbortSignal.timeout(12000) });
  const start = await startSession();
  assert.equal(start.status, 401);
  assert.equal(start.headers.get('x-bri-auth-outcome'), 'mfa-required');
  assert.doesNotMatch(await start.text(), /BACKEND_DIAGNOSTIC/);
  backendStatus = 201;
  backendOutcome = undefined;
  const count = observed.length;
  const started = await startSession();
  assert.equal(started.status, 201);
  assert.equal((await started.json()).status, 'active');
  assert.equal((await startSession('forbidden')).status, 400);
  assert.deepEqual(observed.slice(count), [{ url: '/v1/auth/session', method: 'POST', bearer: `Bearer ${currentToken}` }]);
  const beforeAuthFailure = observed.length;
  currentToken = tokenFor('aal1');
  const aal1 = await signedCookie();
  await redirects('/', aal1, '/auth/mfa/challenge');
  await redirects('/account', aal1, '/auth/mfa/challenge');
  assert.match(await (await get('/auth/mfa/challenge', aal1)).text(), /Authenticator code/);
  providerUnavailable = true;
  await redirects('/', aal1, '/login?reason=auth-unavailable');
  await redirects('/account', aal1, '/login?reason=auth-unavailable');
  assert.equal(observed.length, beforeAuthFailure);
  assert.match(await (await get('/login?reason=session-inactive')).text(), /inactive or expired/);
  console.log('Ordinary optimized Next smoke: signed cookie, AAL1/2, platform/customer separation, exact bearer, safe denial and provider outage passed.');
} finally {
  const exited = once(child, 'exit');
  if (child.exitCode === null && child.signalCode === null) { child.kill(); await exited; }
  backend.closeAllConnections();
  await new Promise(resolve => backend.close(resolve));
}
