import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parsePreparationPayload, parsePreparationReceipt, preparationEnabled, preparationOutcomeForStatus, isPreparationTenant, PreparationInputError } from '../src/lib/customer-admin-client.mjs';
import { customerAdministrationUrl, prepareProxyRequest } from '../src/lib/backend-proxy.mjs';
import { contractEntry } from '../src/lib/customer-administration.mjs';

const a = '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f', b = '2b8e4c11-9f0a-4d3e-8c7b-6a5b4c3d2e1f';
const valid = { first: { provider_user_id: a, mailbox: 'one@example.nl' }, second: { provider_user_id: b, mailbox: 'two@example.nl' } };

test('preparation is held unless explicitly qualified', () => {
  assert.equal(preparationEnabled({}), false);
  assert.equal(preparationEnabled({ BRI_UI_CUSTOMER_ADMIN_PREPARATION: 'true' }), false);
  assert.equal(preparationEnabled({ BRI_UI_CUSTOMER_ADMIN_PREPARATION: 'qualified' }), true);
  assert.equal(contractEntry('administrator-preparation').path, '/v1/platform/customers/{tenant_id}/initial-administrators');
  assert.equal(contractEntry('administrator-preparation').state, 'implemented-held');
});

test('payload is exactly two distinct accounts and cannot carry actor, session or MFA claims', () => {
  assert.deepEqual(parsePreparationPayload({ first: { provider_user_id: a.toUpperCase(), mailbox: ' one@example.nl ' }, second: valid.second }).first, { provider_user_id: a, mailbox: 'one@example.nl' });
  for (const bad of [
    {}, { ...valid, actor: a }, { ...valid, totp_authenticated_at: 1 },
    { ...valid, first: { ...valid.first, session_id: a } },
    { ...valid, second: { ...valid.second, provider_user_id: a } },
    { ...valid, second: { ...valid.second, mailbox: 'ONE@example.nl' } },
    { ...valid, first: { ...valid.first, provider_user_id: 'not-a-uuid' } },
    { ...valid, first: { ...valid.first, mailbox: 'nope' } },
  ]) assert.throws(() => parsePreparationPayload(bad), PreparationInputError);
});

test('only a strict 201 pending receipt with two principals is success', () => {
  assert.deepEqual(parsePreparationReceipt(201, { status: 'pending', principal_ids: [a, b] }), { status: 'pending', principalIds: [a, b] });
  assert.equal(parsePreparationReceipt(200, { status: 'pending', principal_ids: [a, b] }), null);
  assert.equal(parsePreparationReceipt(201, { status: 'active', principal_ids: [a, b] }), null);
  assert.equal(parsePreparationReceipt(201, { status: 'pending', principal_ids: [a] }), null);
  assert.equal(parsePreparationReceipt(201, { status: 'pending', principal_ids: [a, b], extra: 1 }), null);
  assert.deepEqual([201, 401, 403, 404, 422, 500, 504].map(preparationOutcomeForStatus), ['prepared', 'session', 'denied', 'not-enabled', 'invalid', 'unavailable', 'unavailable']);
});

test('fixed backend target only in Supabase mode for a well-formed tenant', () => {
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test' };
  assert.equal(customerAdministrationUrl('tenant-synth-noordlicht', env), 'https://api.example.test/v1/platform/customers/tenant-synth-noordlicht/initial-administrators');
  for (const tenant of ['tenant-../x', 'noordlicht', 'tenant-A', 'tenant-x/../../v1/users']) assert.throws(() => customerAdministrationUrl(tenant, env));
  assert.throws(() => customerAdministrationUrl('tenant-synth-noordlicht', { BRI_UI_AUTH_MODE: 'synthetic' }));
  assert.equal(isPreparationTenant('tenant-synth-noordlicht'), true);
});

test('generic browser proxy still refuses the preparation path', async () => {
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', BRI_UI_CUSTOMER_ADMIN_PREPARATION: 'qualified' };
  const origin = 'https://ui.example.test', path = '/v1/platform/customers/tenant-synth-noordlicht/initial-administrators';
  const request = new Request(`${origin}/api/bri${path}`, { method: 'POST', headers: { origin }, body: JSON.stringify(valid), duplex: 'half' });
  await assert.rejects(prepareProxyRequest(request, path, env, async () => 'token'), e => e.status === 404);
});

test('route handler holds first, checks origin, rejects caller authorization, bounds the body and requires aal2 session token', () => {
  const source = readFileSync(new URL('../src/app/api/platform/customers/[tenantId]/initial-administrators/route.ts', import.meta.url), 'utf8');
  const body = source.slice(source.indexOf('export async function POST'));
  const held = body.indexOf('preparationEnabled()'), origin = body.indexOf('assertSameOriginMutation('), token = body.indexOf('readProxySessionToken(supabase.auth, true)');
  assert.ok(held >= 0);
  assert.ok(held < origin && origin < token);
  assert.match(source, /request\.headers\.has\('authorization'\)/);
  assert.match(source, /MAX_PREPARATION_BODY/);
  assert.match(source, /parsePreparationReceipt\(201/);
  assert.doesNotMatch(source, /export async function (GET|PUT|DELETE|PATCH)/);
});
