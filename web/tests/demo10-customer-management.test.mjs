import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import * as onboarding from '../src/lib/customer-onboarding.mjs';
import { PreparationInputError, lifecycleOutcomeForStatus, lifecycleOutcomes, parseCreationPayload, parseRecoveryPayload, parseRecoveryReceipt } from '../src/lib/customer-admin-client.mjs';
import { customerLifecycleUrl, prepareProxyRequest } from '../src/lib/backend-proxy.mjs';
import { customerAdministrationContract } from '../src/lib/customer-administration.mjs';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test' };
const PA = 'app/(authenticated)/platform-administration';

// Synthetic fixtures only.
const row = (over = {}) => ({ id: 'tenant-synth-a', tenantId: 'tenant-synth-a', name: 'Synthetic A', kind: 'Customer', source: 'Live customer directory',
  activation: 'activated', eligibility: 'meets-floor', activationLabel: 'Activated', eligibilityLabel: '2 of 2 required', eligibleCount: 2, requiredCount: 2, ...over });

test('continuity mirrors the backend governance_state exactly', () => {
  assert.equal(onboarding.continuityState(row()), 'normal');
  assert.equal(onboarding.continuityState(row({ eligibleCount: 3 })), 'normal');
  assert.equal(onboarding.continuityState(row({ eligibleCount: 1, eligibility: 'below-floor' })), 'degraded');
  assert.equal(onboarding.continuityState(row({ eligibleCount: 0, eligibility: 'below-floor' })), 'recovery-required');
  // Not activated is onboarding, never recovery, whatever the counts.
  assert.equal(onboarding.continuityState(row({ activation: 'not-activated', eligibleCount: 0 })), 'onboarding');
  // Platform status context has no counts: below the floor cannot be told apart, so it is unknown.
  const context = { ...row(), eligibleCount: undefined, requiredCount: undefined };
  assert.equal(onboarding.continuityState(context), 'normal');
  assert.equal(onboarding.continuityState({ ...context, eligibility: 'below-floor' }), 'unknown');
  assert.equal(onboarding.continuityState(null), 'unknown');
  for (const key of ['normal', 'degraded', 'recovery-required']) assert.ok(onboarding.CONTINUITY[key].description.length > 20);
});

test('onboarding steps never claim completion the backend did not report', () => {
  const fresh = row({ activation: 'not-activated', eligibility: 'below-floor', eligibleCount: 1 });
  const steps = onboarding.onboardingSteps(fresh, {});
  assert.deepEqual(steps.map(s => s.state), ['done', 'done', 'current', 'blocked']);
  assert.match(steps[2].detail, /1 of 2 eligible now/);
  assert.match(steps[2].note, /Held in this environment/);
  const ready = onboarding.onboardingSteps(row({ activation: 'not-activated', eligibleCount: 2 }), { preparation: true, lifecycle: true });
  assert.deepEqual(ready.map(s => s.state), ['done', 'done', 'done', 'current']);
  assert.equal(ready[3].note, null);
  assert.deepEqual(onboarding.onboardingSteps(row(), {}).map(s => s.state), ['done', 'done', 'done', 'done']);
});

test('platform indicators count only real rows; totals marked incomplete without the directory', () => {
  const rows = [row(), row({ id: 'b', activation: 'not-activated', eligibleCount: 0, eligibility: 'below-floor' }),
    row({ id: 'c', eligibleCount: 0, eligibility: 'below-floor' }), row({ id: 'd', eligibleCount: 1, eligibility: 'below-floor' })];
  assert.deepEqual(onboarding.platformIndicators(rows, { complete: true }), { complete: true, total: 4, active: 3, onboarding: 1, degraded: 1, recoveryRequired: 1 });
  assert.equal(onboarding.platformIndicators([], { complete: false }).complete, false);
  const page = read(`${PA}/page.tsx`);
  // Without the directory the overview shows '—' rather than counts inferred from one customer.
  assert.match(page, /counts && complete && n !== undefined \? n : '—'/);
  assert.doesNotMatch(page, /Math\.random|placeholder|faker/i);
});

test('search and filter run over the server rows only', () => {
  const rows = [row({ name: 'Gemeente Synth', tenantId: 'tenant-gemeente-synth' }), row({ id: 'x', name: 'Other', tenantId: 'tenant-other', activation: 'not-activated' }),
    row({ id: 'y', name: 'Lost', tenantId: 'tenant-lost', eligibleCount: 0 })];
  assert.deepEqual(onboarding.filterCustomers(rows, { query: 'gemeente' }).map(r => r.name), ['Gemeente Synth']);
  assert.deepEqual(onboarding.filterCustomers(rows, { query: 'TENANT-OTHER' }).map(r => r.name), ['Other']);
  assert.deepEqual(onboarding.filterCustomers(rows, { status: 'onboarding' }).map(r => r.name), ['Other']);
  assert.deepEqual(onboarding.filterCustomers(rows, { status: 'attention' }).map(r => r.name), ['Lost']);
  assert.equal(onboarding.filterCustomers(rows, { status: 'active' }).length, 2);
  const browser = read('components/customer-directory-browser.tsx');
  assert.doesNotMatch(browser, /fetch\(/, 'filtering makes no extra request');
});

test('organisation types are descriptive and organisation-independent; identifiers are valid', () => {
  assert.ok(onboarding.ORGANISATION_TYPES.length >= 8);
  assert.ok(onboarding.ORGANISATION_TYPES.some(([v]) => v === 'commercial'));
  for (const [value] of onboarding.ORGANISATION_TYPES) parseCreationPayload({ tenant_id: 'tenant-synth-org', display_name: 'Synthetic Org', sector: value, root_name: 'Synthetic Org' });
  assert.equal(onboarding.organisationTypeLabel('water-authority'), 'Water authority');
  assert.equal(onboarding.organisationTypeLabel(undefined), null);
  assert.equal(onboarding.suggestIdentifier('Gemeente Ñoordlicht — Test!!'), 'gemeente-noordlicht-test');
  assert.equal(onboarding.suggestIdentifier('  '), '');
  parseCreationPayload({ tenant_id: `tenant-${onboarding.suggestIdentifier('Black Raven Studios')}`, display_name: 'Black Raven Studios', sector: 'internal-development', root_name: 'Black Raven Studios' });
  assert.equal(onboarding.formatDate('2026-12-11T10:00:00Z'), '11 Dec 2026');
  assert.equal(onboarding.formatDate('nope'), null);
});

test('creation wizard validates with the server parser and reports success only on a matching receipt', () => {
  const wizard = read('components/customer-onboarding-wizard.tsx');
  assert.match(wizard, /parseCreationPayload\(draft\(\)\)/);
  assert.match(wizard, /response\.status === 201 && body\?\.outcome === 'created' && body\.receipt\?\.tenantId === payload\.tenant_id/);
  assert.match(wizard, /disabled=\{!enabled \|\| pending\}/);
  assert.doesNotMatch(wizard, /contact_email|phone|primaryContact/i, 'no contact data collected that the contract cannot store');
  for (const bad of [{ tenant_id: 'tenant-ab', display_name: 'A', sector: 'municipality', root_name: 'Root' },
    { tenant_id: 'tenant-ok-name', display_name: 'Name', sector: 'x', root_name: 'Root' }]) assert.throws(() => parseCreationPayload(bad), PreparationInputError);
});

test('recovery: strict payload, exact receipt, fixed target, distinct 409 outcome', async () => {
  assert.deepEqual(parseRecoveryPayload({ provider_user_id: 'A1111111-1111-4111-8111-111111111111', mailbox: ' admin@example.test ' }),
    { provider_user_id: 'a1111111-1111-4111-8111-111111111111', mailbox: 'admin@example.test' });
  for (const bad of [{ provider_user_id: 'x', mailbox: 'a@b.c' }, { provider_user_id: 'a1111111-1111-4111-8111-111111111111', mailbox: 'nope' },
    { provider_user_id: 'a1111111-1111-4111-8111-111111111111', mailbox: 'a@b.c', tenant: 'other' }]) assert.throws(() => parseRecoveryPayload(bad), PreparationInputError);
  const id = 'b2222222-2222-4222-8222-222222222222';
  assert.deepEqual(parseRecoveryReceipt(201, { principal_id: id, status: 'pending', next: 'administrator_confirmation' }), { principalId: id, status: 'pending' });
  assert.equal(parseRecoveryReceipt(200, { principal_id: id, status: 'pending', next: 'administrator_confirmation' }), null);
  assert.equal(parseRecoveryReceipt(201, { principal_id: id, status: 'active', next: 'administrator_confirmation' }), null);
  assert.equal(parseRecoveryReceipt(201, { principal_id: id, status: 'pending', next: 'administrator_confirmation', eligible: true }), null);
  assert.equal(lifecycleOutcomeForStatus(409, 'recover'), 'recovery-not-required');
  assert.ok(lifecycleOutcomes['recovery-not-required'].includes('confirms their access again'));
  assert.equal(customerLifecycleUrl('recover', 'tenant-abc', env), 'https://api.example.test/v1/platform/customers/tenant-abc/recovery-administrators');
  assert.throws(() => customerLifecycleUrl('recover', 'tenant-../x', env));
  const origin = 'https://ui.example.test';
  const request = new Request(`${origin}/api/bri/v1/platform/customers/tenant-abc/recovery-administrators`, { method: 'POST', headers: { origin }, body: '{}', duplex: 'half' });
  await assert.rejects(prepareProxyRequest(request, '/v1/platform/customers/tenant-abc/recovery-administrators', env, async () => 'token'), e => e.status === 404, 'generic proxy never forwards it');
  const route = read('app/api/platform/customers/[tenantId]/recovery-administrators/route.ts');
  assert.match(route, /forwardLifecycle\(request, 'recover'/);
  assert.match(route, /isPreparationTenant\(tenantId\)/);
});

test('recovery is offered only for activated customers below the minimum; suspension never gated', () => {
  const detail = read(`${PA}/customers/[customerId]/page.tsx`);
  assert.match(detail, /activated && \(continuity === 'degraded' \|\| continuity === 'recovery-required'\) && <div className="subsection">\s*<RecoveryAdministratorForm/);
  assert.match(detail, /enabled=\{flags\.lifecycle\}/);
  assert.match(read('components/customer-management.tsx'), /Suspension and revocation are never blocked by the minimum/);
});

test('platform pages stay behind the platform gate and expose no customer knowledge', () => {
  for (const file of ['page.tsx', 'customers/page.tsx', 'customers/new/page.tsx', 'customers/[customerId]/page.tsx']) {
    const source = read(`${PA}/${file}`);
    assert.match(source, /requireNavigationContext\('platform'\)/, file);
    assert.match(source, /session\.mode === 'synthetic'/, file);
    assert.doesNotMatch(source, /href="\/(?:knowledge|intelligence|sources|organization|users)|readWorkspaceContext|\/v1\/knowledge/, file);
  }
  // Read failures become an explicit unavailable state, never invented rows.
  for (const file of ['page.tsx', 'customers/page.tsx', 'customers/[customerId]/page.tsx']) {
    assert.match(read(`${PA}/${file}`), /catch \{ (?:customers|rows) = null; \}/, file);
  }
});

test('awaiting contracts are labelled, not simulated', () => {
  const detail = read(`${PA}/customers/[customerId]/page.tsx`);
  // Release 2 completion: the audit history moved to Platform Administration; the customer page links to it.
  assert.doesNotMatch(detail, /AuditPanel|id="audit"|AwaitingContract/);
  assert.match(detail, /platformAuditEnabled\(\) && [\s\S]*?\/platform-administration\/audit\?customer=/);
  // Release 2: the platform view no longer shows the customer's organisation structure (customer workspace, Release 4).
  assert.doesNotMatch(detail, /StructurePanel|id="structure"/);
  const ids = customerAdministrationContract.map(entry => entry.id);
  for (const id of ['customer-directory', 'administrator-recovery', 'customer-profile', 'customer-audit']) assert.ok(ids.includes(id), id);
  assert.equal(customerAdministrationContract.find(e => e.id === 'customer-audit').state, 'implemented-held');
});

test('directory parsing accepts optional sector and creation date only when valid', async () => {
  const source = read('lib/platform-customers.ts');
  assert.match(source, /optionalText\(sector, 60\)/);
  assert.match(source, /optionalTimestamp\(created_at\)/);
  assert.match(source, /eligibleCount: eligible_administrators, requiredCount: required_administrators/);
});

function renderComponent(file, name, props) {
  const exports = {};
  const source = read(file);
  const code = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText;
  const local = { '@/components/customer-administration-views': { StatusPill: ({ tone, children }) => React.createElement('span', { className: `status-pill status-${tone}` }, children) },
    '@/lib/customer-onboarding.mjs': onboarding };
  vm.runInNewContext(code, { exports, require: id => local[id] ?? require(id) });
  return renderToStaticMarkup(React.createElement(exports[name], props));
}

test('continuity panel renders each state with the account-level, same-person model', () => {
  const normal = renderComponent('components/customer-management.tsx', 'ContinuityPanel', { customer: row() });
  assert.match(normal, /Normal/); assert.match(normal, /may belong to the same person/);
  assert.match(normal, /Platform administrator authority never counts/);
  assert.doesNotMatch(normal, /two (?:different|independent) (?:people|persons|humans)/i);
  assert.match(renderComponent('components/customer-management.tsx', 'ContinuityPanel', { customer: row({ eligibleCount: 1 }) }), /Degraded/);
  const lost = renderComponent('components/customer-management.tsx', 'ContinuityPanel', { customer: row({ eligibleCount: 0 }) });
  assert.match(lost, /Recovery required/); assert.match(lost, /status-danger/);
  const steps = renderComponent('components/customer-management.tsx', 'OnboardingStepper', { steps: onboarding.onboardingSteps(row({ activation: 'not-activated', eligibleCount: 0 }), {}) });
  assert.match(steps, /aria-current="step"/); assert.match(steps, /Blocked/);
});
