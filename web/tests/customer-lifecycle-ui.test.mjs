import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { lifecycleEnabled, parseCreationPayload, parseCreationReceipt, parseActivationReceipt, parseConfirmationReceipt, lifecycleOutcomeForStatus, PreparationInputError } from '../src/lib/customer-admin-client.mjs';
import { customerLifecycleUrl, prepareProxyRequest } from '../src/lib/backend-proxy.mjs';
import { activationReadiness } from '../src/lib/customer-administration.mjs';

const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test' };

test('lifecycle is held unless explicitly qualified', () => {
  assert.equal(lifecycleEnabled({}), false);
  assert.equal(lifecycleEnabled({ BRI_UI_CUSTOMER_LIFECYCLE: 'true' }), false);
  assert.equal(lifecycleEnabled({ BRI_UI_CUSTOMER_LIFECYCLE: 'qualified' }), true);
});

test('creation payload is strict and carries no actor or authority claims', () => {
  const ok = parseCreationPayload({ tenant_id: 'tenant-black-raven-studios', display_name: ' Black Raven Studios ', sector: 'internal-development', root_name: 'Black Raven Studios' });
  assert.equal(ok.display_name, 'Black Raven Studios');
  for (const bad of [
    { tenant_id: 'tenant-x', display_name: 'X', sector: 'm', root_name: 'R', actor: 'me' },
    { tenant_id: 'Tenant-Bad', display_name: 'Name', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-a--b', display_name: 'Name', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-ok-name', display_name: 'Na\nme', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-ok-name', display_name: 'Black\u202eRaven', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-ok-name', display_name: 'Zero\u200bWidth', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-ok-name', display_name: 'Name', sector: 'municipality' },
  ]) assert.throws(() => parseCreationPayload(bad), PreparationInputError);
});

test('only exact server receipts count as success', () => {
  assert.deepEqual(parseCreationReceipt(201, { tenant_id: 'tenant-abc', status: 'created', reauthentication_required: true }, 'tenant-abc'), { tenantId: 'tenant-abc', reauthenticationRequired: true });
  assert.equal(parseCreationReceipt(201, { tenant_id: 'tenant-bcd', status: 'created', reauthentication_required: true }, 'tenant-abc'), null);
  assert.equal(parseCreationReceipt(200, { tenant_id: 'tenant-abc', status: 'created', reauthentication_required: true }, 'tenant-abc'), null);
  assert.deepEqual(parseActivationReceipt(200, { tenant_id: 'tenant-abc', status: 'activated' }, 'tenant-abc'), { tenantId: 'tenant-abc' });
  assert.equal(parseActivationReceipt(200, { tenant_id: 'tenant-abc', status: 'activated', extra: 1 }, 'tenant-abc'), null);
  assert.deepEqual(parseConfirmationReceipt(200, { tenant_id: 'tenant-abc', first_confirmation: true, eligibility: 'persistent' }), { tenantId: 'tenant-abc', firstConfirmation: true });
  assert.equal(parseConfirmationReceipt(200, { tenant_id: 'tenant-abc', first_confirmation: 'yes', eligibility: 'persistent' }), null);
  assert.equal(parseConfirmationReceipt(200, { tenant_id: 'tenant-abc', first_confirmation: true, eligible_for_minutes: 15 }), null);
  assert.equal(lifecycleOutcomeForStatus(409, 'activate'), 'below-minimum');
  assert.equal(lifecycleOutcomeForStatus(409, 'create'), 'conflict');
});

test('fixed lifecycle targets; generic proxy still forwards none of them', async () => {
  assert.equal(customerLifecycleUrl('create', undefined, env), 'https://api.example.test/v1/platform/customers');
  assert.equal(customerLifecycleUrl('activate', 'tenant-abc', env), 'https://api.example.test/v1/platform/customers/tenant-abc/activation');
  assert.equal(customerLifecycleUrl('confirm', undefined, env), 'https://api.example.test/v1/customer-administrator/confirmation');
  for (const [op, t] of [['activate', 'tenant-../x'], ['activate', undefined], ['delete', 'tenant-abc']]) assert.throws(() => customerLifecycleUrl(op, t, env));
  assert.throws(() => customerLifecycleUrl('create', undefined, { BRI_UI_AUTH_MODE: 'synthetic' }));
  const origin = 'https://ui.example.test';
  for (const path of ['/v1/platform/customers', '/v1/platform/customers/tenant-abc/activation', '/v1/customer-administrator/confirmation']) {
    const request = new Request(`${origin}/api/bri${path}`, { method: 'POST', headers: { origin }, body: '{}', duplex: 'half' });
    await assert.rejects(prepareProxyRequest(request, path, env, async () => 'token'), e => e.status === 404, path);
  }
});

test('activation is offered only when the floor is met and the operation is enabled', () => {
  const base = { id: 'tenant-abc', name: 'A', tenantId: 'tenant-abc', kind: 'Customer', activation: 'not-activated', eligibility: 'meets-floor' };
  assert.equal(activationReadiness(base, { operationAvailable: true }).state, 'ready');
  assert.equal(activationReadiness(base).state, 'awaiting-integration');
  assert.equal(activationReadiness({ ...base, eligibility: 'below-floor' }, { operationAvailable: true }).state, 'blocked');
  assert.equal(activationReadiness({ ...base, activation: 'activated' }, { operationAvailable: true }).state, 'activated');
});

test('every lifecycle route holds first, checks origin, rejects caller Authorization and needs an aal2 token', () => {
  const helper = readFileSync(new URL('../src/lib/lifecycle-route.ts', import.meta.url), 'utf8');
  const body = helper.slice(helper.indexOf('export async function forwardLifecycle'));
  assert.match(helper, /readBounded\(request, MAX_PREPARATION_BODY\)/);
  assert.match(helper, /readBounded\(request, 0\)/);
  assert.doesNotMatch(helper, /request\.text\(\)/);
  const order = ['lifecycleEnabled()', 'assertSameOriginMutation(', "request.headers.has('authorization')", 'readProxySessionToken(supabase.auth, true)'].map(m => body.indexOf(m));
  assert.ok(order.every(i => i > 0) && order.every((v, i) => i === 0 || v > order[i - 1]), order.join(','));
  for (const route of ['platform/customers/route.ts', 'platform/customers/[tenantId]/activation/route.ts', 'customer-administrator/confirmation/route.ts']) {
    const source = readFileSync(new URL(`../src/app/api/${route}`, import.meta.url), 'utf8');
    assert.match(source, /forwardLifecycle\(request, '(create|activate|confirm)'/);
    assert.doesNotMatch(source, /export async function (GET|PUT|PATCH|DELETE)/);
  }
});
