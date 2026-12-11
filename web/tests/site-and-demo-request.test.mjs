import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { BRS_SUPPORT_URL, EXTERNAL_LINK } from '../src/lib/site.mjs';
import { WORKSPACE_HOME } from '../src/lib/routes.mjs';
import * as demo from '../src/lib/demo-request.mjs';

const read = path => readFile(new URL(`../src/${path}`, import.meta.url), 'utf8');
const NOW = Date.UTC(2026, 11, 11, 10, 0, 0);
const READY_ENV = {
  BRI_DEMO_REQUEST_DELIVERY: 'enabled', BRI_SMTP_HOST: 'smtp.test.invalid', BRI_SMTP_PORT: '587', BRI_SMTP_USER: 'u', BRI_SMTP_PASSWORD: 'p',
  BRI_DEMO_REQUEST_FROM: 'BRI website <bri@brstudios.nl>', BRI_TURNSTILE_SECRET_KEY: 'test-secret', BRI_WEB_ORIGIN: 'https://bri.brstudios.nl',
};

function form(overrides = {}) {
  const f = new FormData();
  const base = { fullName: 'Test Persoon', organisation: 'Gemeente Synthetisch', jobTitle: 'Informatiemanager', email: 'test.persoon@example.org', phone: '', message: 'Synthetic test.', privacy: 'accepted', website: '', startedAt: String(NOW - 10_000), 'cf-turnstile-response': 'tok' };
  for (const [k, v] of Object.entries({ ...base, ...overrides })) if (v !== undefined) f.set(k, v);
  for (const v of overrides.interestsList ?? ['knowledge', 'governance']) f.append('interests', v);
  f.delete('interestsList');
  return f;
}

function deps(extra = {}) {
  const sent = [];
  return { sent, d: { env: READY_ENV, now: NOW, clientKey: 'k', allow: () => true, verifyTurnstile: async () => true, sendMail: async (_c, mail) => { sent.push(mail); }, ...extra } };
}

test('routing: the workspace lives at its own entry route, the homepage is public at /', async () => {
  assert.equal(WORKSPACE_HOME, '/workspace');
  const home = await read('app/page.tsx');
  assert.match(home, /force-static/);
  assert.doesNotMatch(home, /requireNavigationContext|readWorkspace|createSupabase|cookies\(|headers\(|backend-proxy/);
  await read('app/(authenticated)/(workspace)/workspace/page.tsx');
  await assert.rejects(read('app/(authenticated)/(workspace)/page.tsx'));
  for (const file of ['components/app-shell.tsx', 'components/workspace-navigation.tsx', 'lib/workspace-registry.mjs', 'app/auth/session-unavailable/page.tsx', 'lib/navigation-session.ts', 'lib/auth-flow.mjs', 'app/auth/administrator-confirmation/page.tsx', 'app/login/page.tsx']) {
    const source = await read(file);
    assert.doesNotMatch(source, /href[:=]\s*['"]\/['"]/, `${file} must not send the workspace to the public homepage`);
    assert.doesNotMatch(source, /redirect\(\s*['"`]\/(?:['"`?])/, `${file} must not redirect to the public homepage`);
  }
});

test('support: one BRS client-portal destination, opened safely in a new tab', async () => {
  assert.equal(BRS_SUPPORT_URL, 'https://blackravenstudios.nl/login?portal=clients');
  assert.deepEqual({ ...EXTERNAL_LINK }, { target: '_blank', rel: 'noopener noreferrer', referrerPolicy: 'no-referrer' });
  const brand = await read('components/brand.tsx');
  assert.match(brand, /href=\{BRS_SUPPORT_URL\}[^>]*\{\.\.\.EXTERNAL_LINK\}/);
  for (const file of ['app/page.tsx', 'components/app-shell.tsx', 'components/auth-frame.tsx']) assert.match(await read(file), /<SupportLink/);
  // No token, session or user data is appended to the portal URL.
  assert.doesNotMatch(brand, /BRS_SUPPORT_URL\s*\+|token|session/i);
});

test('identity: no legacy green brand palette remains in the stylesheet', async () => {
  const css = await read('app/globals.css');
  for (const legacy of ['#1e4a42', '#1e3834', '#d9ebe2', '#173a35', 'DM Sans', 'Newsreader']) assert.ok(!css.includes(legacy), legacy);
});

test('demo request: disabled delivery never reports success and sends nothing', async () => {
  const { sent, d } = deps({ env: {} });
  const result = await demo.handleDemoRequest(form(), d);
  assert.equal(result.status, 'unavailable');
  assert.equal(sent.length, 0);
  const incomplete = await demo.handleDemoRequest(form(), { ...d, env: { BRI_DEMO_REQUEST_DELIVERY: 'enabled' } });
  assert.equal(incomplete.status, 'unavailable');
});

test('demo request: a valid synthetic submission produces the specified notification', async () => {
  const { sent, d } = deps();
  const result = await demo.handleDemoRequest(form(), d);
  assert.deepEqual(result, { status: 'sent' });
  assert.equal(sent.length, 1);
  const [mail] = sent;
  assert.equal(mail.to, 'info@brstudios.nl');
  assert.equal(mail.subject, 'New BRI Demo Request — Gemeente Synthetisch');
  assert.equal(mail.replyTo, 'test.persoon@example.org');
  assert.equal(mail.from, 'BRI website <bri@brstudios.nl>');
  assert.match(mail.text, /Submitted: 2026-12-11T10:00:00.000Z \(UTC\)/);
  assert.match(mail.text, /Origin:\s+BRI website request-a-demo form \(https:\/\/bri\.brstudios\.nl\)/);
  assert.match(mail.text, /Knowledge Intelligence, Governance, security and traceability/);
});

test('demo request: recipient is configurable server-side', async () => {
  const { sent, d } = deps({ env: { ...READY_ENV, BRI_DEMO_REQUEST_RECIPIENT: 'sales@brstudios.nl' } });
  await demo.handleDemoRequest(form(), d);
  assert.equal(sent[0].to, 'sales@brstudios.nl');
});

test('demo request: header injection is rejected before any delivery', async () => {
  for (const overrides of [{ organisation: 'Acme\r\nBcc: victim@example.org' }, { email: 'a@example.org\nBcc: x@example.org' }, { fullName: 'A\u2028B' }, { email: 'Name <a@example.org>' }]) {
    const { sent, d } = deps();
    const result = await demo.handleDemoRequest(form(overrides), d);
    assert.equal(result.status, 'invalid', JSON.stringify(overrides));
    assert.equal(sent.length, 0);
  }
});

test('demo request: required fields, privacy acknowledgement and interest whitelist', async () => {
  const { sent, d } = deps();
  const result = await demo.handleDemoRequest(form({ fullName: '', organisation: undefined, privacy: undefined, interestsList: ['knowledge', 'evil'] }), d);
  assert.equal(result.status, 'invalid');
  assert.deepEqual(Object.keys(result.errors).sort(), ['fullName', 'interests', 'organisation', 'privacy']);
  assert.equal(sent.length, 0);
  const none = await demo.handleDemoRequest(form({ interestsList: [] }), d);
  assert.ok(none.errors.interests);
});

test('demo request: bots, flooding and failed human checks are refused', async () => {
  const { sent, d } = deps();
  assert.equal((await demo.handleDemoRequest(form({ website: 'http://spam' }), d)).status, 'error');
  assert.equal((await demo.handleDemoRequest(form({ startedAt: String(NOW - 500) }), d)).status, 'error');
  assert.equal((await demo.handleDemoRequest(form({ startedAt: 'x' }), d)).status, 'error');
  assert.equal((await demo.handleDemoRequest(form(), { ...d, verifyTurnstile: async () => false })).status, 'error');
  const allow = demo.createRateLimiter({ limit: 2, windowMs: 1000 });
  const limited = { ...d, allow };
  assert.equal((await demo.handleDemoRequest(form(), limited)).status, 'sent');
  assert.equal((await demo.handleDemoRequest(form(), limited)).status, 'sent');
  assert.equal((await demo.handleDemoRequest(form(), limited)).status, 'error');
  assert.equal(allow('k', NOW + 1000), true, 'window resets');
  assert.equal(sent.length, 2);
});

test('demo request: a mail-server failure is reported as failure, never success', async () => {
  const logs = [];
  const { d } = deps({ sendMail: async () => { throw Object.assign(new Error('secret detail'), { code: 'EAUTH' }); }, log: (...a) => logs.push(a) });
  const result = await demo.handleDemoRequest(form(), d);
  assert.equal(result.status, 'error');
  assert.equal(result.message, demo.GENERIC_FAILURE);
  assert.deepEqual(logs, [['demo_request_delivery_failed', 'EAUTH']]);
});

test('demo request: configuration problems are named, values never echoed', () => {
  const status = demo.readDemoDeliveryConfig({ ...READY_ENV, BRI_SMTP_PORT: 'nope', BRI_DEMO_REQUEST_FROM: 'x\r\nBcc: y@z.org' });
  assert.deepEqual(status, { state: 'invalid', problems: ['BRI_SMTP_PORT', 'BRI_DEMO_REQUEST_FROM'] });
  assert.deepEqual(demo.readDemoDeliveryConfig({ BRI_DEMO_REQUEST_DELIVERY: 'enabled' }).state, 'incomplete');
  // The Turnstile hostname check can never be skipped silently.
  assert.deepEqual(demo.readDemoDeliveryConfig({ ...READY_ENV, BRI_WEB_ORIGIN: undefined }), { state: 'incomplete', missing: ['BRI_WEB_ORIGIN'] });
  assert.deepEqual(demo.readDemoDeliveryConfig({ ...READY_ENV, BRI_WEB_ORIGIN: 'http://bri.brstudios.nl' }), { state: 'invalid', problems: ['BRI_WEB_ORIGIN'] });
});

test('demo request: Turnstile verification checks success, hostname and action', async () => {
  const reply = body => async () => ({ ok: true, json: async () => body });
  const opts = { secret: 's', expectedHostname: 'bri.brstudios.nl' };
  assert.equal(await demo.verifyTurnstileToken('t', { ...opts, fetchImpl: reply({ success: true, hostname: 'bri.brstudios.nl', action: 'demo_request' }) }), true);
  assert.equal(await demo.verifyTurnstileToken('t', { ...opts, fetchImpl: reply({ success: true, hostname: 'evil.example', action: 'demo_request' }) }), false);
  assert.equal(await demo.verifyTurnstileToken('t', { ...opts, fetchImpl: reply({ success: true, hostname: 'bri.brstudios.nl', action: 'login' }) }), false);
  assert.equal(await demo.verifyTurnstileToken('t', { ...opts, fetchImpl: reply({ success: false }) }), false);
  assert.equal(await demo.verifyTurnstileToken('', { ...opts, fetchImpl: reply({ success: true }) }), false);
  assert.equal(await demo.verifyTurnstileToken('t', { ...opts, fetchImpl: async () => { throw new Error('down'); } }), false);
  assert.equal(await demo.verifyTurnstileToken('t', { secret: 's', fetchImpl: reply({ success: true, hostname: 'x', action: 'demo_request' }) }), false, 'no hostname, no pass');
});

test('demo request: nothing is stored and the action uses no database or BRI API', async () => {
  const action = await read('app/request-demo/actions.ts');
  assert.match(action, /'use server'/);
  assert.doesNotMatch(action, /supabase|DATABASE_URL|backend-proxy|fetch\(|writeFile|cookies\(/i);
  assert.doesNotMatch(action, /x-real-ip|'x-forwarded-for'/, 'only the platform-set client address header is trusted');
  const lib = await read('lib/demo-request.mjs');
  assert.doesNotMatch(lib, /supabase|insert|writeFile|localStorage/i);
  const formSource = await read('components/demo-request-form.tsx');
  assert.match(formSource, /name="privacy"/);
  assert.doesNotMatch(formSource, /newsletter|subscribe"/i);
});

test('routing: sign-in returns an already admitted session to the workspace, without a loop', async () => {
  const login = await read('app/login/page.tsx');
  assert.match(login, /if \(enabled && !reason && await alreadyAdmitted\(\)\) redirect\(WORKSPACE_HOME\)/);
  assert.match(login, /catch \{\s*return false;/);
});
