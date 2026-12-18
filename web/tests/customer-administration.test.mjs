import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import {
  ADMINISTRATOR_FLOOR, activationReadiness, contractEntry, customerAdministrationContract, customerDirectory,
  findCustomer, onboardingDraftDocument, validateAdministratorNominations, validateCustomerDraft,
} from '../src/lib/customer-administration.mjs';
import { availableWorkspaces, parseWorkspaceContext, workspaceForPath } from '../src/lib/workspace-registry.mjs';
import { prepareProxyRequest } from '../src/lib/backend-proxy.mjs';
import { formatSearchEvidenceMarkdown } from '../src/lib/protected-knowledge.mjs';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

const platform = (activation, eligibility) => parseWorkspaceContext({ workspace: 'platform', noordlicht: { activation, eligibility }, authorization: { platform_administrator: true, customers: [] } });
const customerContext = parseWorkspaceContext({ workspace: 'customer', authorization: { platform_administrator: false, customers: [{ tenant_id: 'tenant-synth-noordlicht', administrator: true, permissions: ['knowledge:read'] }] } });

function views() {
  const exports = {};
  const source = readFileSync(new URL('../src/components/customer-administration-views.tsx', import.meta.url), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS } }).outputText;
  vm.runInNewContext(code, { exports, require });
  return exports;
}

test('customer listing comes only from the verified platform status contract', () => {
  const list = customerDirectory(platform('not-activated', 'below-floor'));
  assert.deepEqual(list.map(c => [c.id, c.tenantId, c.activation, c.eligibility]), [['noordlicht', 'tenant-synth-noordlicht', 'not-activated', 'below-floor']]);
  assert.equal(list[0].source, 'Live platform status');
  assert.deepEqual(customerDirectory(customerContext), [], 'customer users never see platform customer administration');
  assert.deepEqual(customerDirectory(null), []);
  assert.equal(findCustomer(platform('activated', 'meets-floor'), 'black-raven-studios'), null, 'no customer is invented');
});

test('activation readiness never reports an operation as available or performed', () => {
  const blocked = activationReadiness(findCustomer(platform('not-activated', 'below-floor'), 'noordlicht'));
  assert.equal(blocked.state, 'blocked');
  assert.equal(blocked.checks.find(c => c.id === 'administrator-floor').state, 'unmet');
  const ready = activationReadiness(findCustomer(platform('not-activated', 'meets-floor'), 'noordlicht'));
  assert.equal(ready.state, 'awaiting-integration');
  assert.equal(ready.checks.find(c => c.id === 'activation-endpoint').state, 'pending-integration');
  const unknown = activationReadiness(findCustomer(platform('not-activated', 'unavailable'), 'noordlicht'));
  assert.equal(unknown.state, 'unknown');
  assert.equal(activationReadiness(findCustomer(platform('activated', 'meets-floor'), 'noordlicht')).state, 'activated');
  assert.equal(activationReadiness(null).state, 'unknown');
});

test('customer creation drafts validate input and never claim submission', () => {
  const bad = validateCustomerDraft({ displayName: 'X', slug: 'Bad Slug', kind: 'other', primaryContactEmail: 'nope' });
  assert.equal(bad.ok, false);
  assert.deepEqual(Object.keys(bad.errors).sort(), ['displayName', 'kind', 'primaryContactEmail', 'slug']);
  assert.ok(validateCustomerDraft({ displayName: 'Noordlicht', slug: 'noordlicht', kind: 'customer', primaryContactEmail: 'a@b.nl' }).errors.slug, 'existing identifier rejected');
  const good = validateCustomerDraft({ displayName: ' Black Raven Studios ', slug: 'Black-Raven-Studios', kind: 'internal-development', primaryContactEmail: 'Ops@Example.NL' });
  assert.equal(good.ok, true);
  assert.equal(good.draft.proposedTenantId, 'tenant-black-raven-studios');
  assert.equal(good.draft.primaryContactEmail, 'ops@example.nl');
  const document = onboardingDraftDocument({ customer: good.draft, preparedAt: '2026-12-09T00:00:00Z' });
  assert.equal(document.submitted, false);
  assert.equal(document.status, 'draft-not-submitted');
  assert.match(document.notice, /does not create a customer, account, invitation, grant or activation/);
});

test('initial administrator preparation requires the floor and separate accounts', () => {
  assert.equal(ADMINISTRATOR_FLOOR, 2);
  assert.equal(validateAdministratorNominations([{ displayName: 'Ann', email: 'a@x.nl' }]).ok, false);
  const duplicate = validateAdministratorNominations([{ displayName: 'Ann', email: 'a@x.nl' }, { displayName: 'Ann B', email: 'A@x.nl' }]);
  assert.equal(duplicate.ok, false);
  assert.match(duplicate.errors[1].email, /separate account/);
  const same = validateAdministratorNominations([{ displayName: 'Ann', email: 'ann@x.nl' }, { displayName: 'Ann', email: 'ann.admin@x.nl' }]);
  assert.equal(same.ok, true, 'one person may hold two distinct administrator accounts');
});

test('pending integration endpoints are not forwarded by the browser proxy', async () => {
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test' };
  const origin = 'https://ui.example.test';
  const pending = customerAdministrationContract.filter(entry => entry.state !== 'available');
  assert.ok(pending.length >= 5);
  for (const entry of pending) {
    const path = entry.path.replace('{customer_id}', 'noordlicht').replace('{tenant_id}', 'tenant-synth-noordlicht');
    const request = new Request(`${origin}/api/bri${path}`, { method: entry.method, headers: { origin }, ...(entry.method === 'POST' ? { body: '{}', duplex: 'half' } : {}) });
    await assert.rejects(prepareProxyRequest(request, path, env, async () => 'signed.token'), error => error.status >= 400, `${entry.method} ${path}`);
  }
  assert.equal(contractEntry('administrator-eligibility').state, 'available');
});

test('platform navigation exposes Customers and Audit history only to platform administrators', () => {
  const list = availableWorkspaces(platform('not-activated', 'below-floor'));
  const admin = list.find(w => w.id === 'platform-administration');
  assert.deepEqual(admin.navigation.map(n => n.id), ['overview', 'customers', 'audit']);
  assert.equal(workspaceForPath('/platform-administration/audit', list), 'platform-administration');
  assert.equal(workspaceForPath('/platform-administration/customers/noordlicht', list), 'platform-administration');
  assert.equal(availableWorkspaces(customerContext).some(w => w.id === 'platform-administration'), false);
});

test('customer views show live status in plain language without working-looking controls', () => {
  const { CustomerDirectoryTable, ActivationPanel, IntegrationBoundaryTable, EligibilityPanel } = views();
  const customer = findCustomer(platform('not-activated', 'below-floor'), 'noordlicht');
  const table = renderToStaticMarkup(React.createElement(CustomerDirectoryTable, { customers: [customer] }));
  assert.match(table, /Noordlicht/);
  assert.match(table, /tenant-synth-noordlicht/);
  assert.match(table, /Fewer than two eligible administrators/);
  assert.match(renderToStaticMarkup(React.createElement(CustomerDirectoryTable, { customers: [] })), /No customer status is available/);
  const activation = renderToStaticMarkup(React.createElement(ActivationPanel, { readiness: activationReadiness(customer) }));
  assert.match(activation, /Blocked/);
  assert.match(activation, /Activation is not available yet/);
  assert.doesNotMatch(activation, /<button|<form|successfully/i);
  // Release 2 feedback: no integration boundary, API path or technical vocabulary in the activation interface.
  assert.doesNotMatch(activation, /Integration boundary|\/v1\/|floor|tenant|contract/i);
  const done = renderToStaticMarkup(React.createElement(ActivationPanel, { readiness: activationReadiness(findCustomer(platform('activated', 'meets-floor'), 'noordlicht')) }));
  assert.doesNotMatch(done, /Activation is not available yet/);
  const ready = activationReadiness(findCustomer(platform('not-activated', 'meets-floor'), 'noordlicht'), { operationAvailable: true, freshnessMinutes: 60 });
  assert.equal(ready.state, 'ready');
  assert.match(ready.checks.find(c => c.id === 'activation-endpoint').detail, /older than 60 minutes/);
  assert.doesNotMatch(JSON.stringify(ready.checks.map(c => [c.label, c.detail]).concat(ready.summary)), /15 minutes|floor|contract|tenant/i);
  const boundaries = renderToStaticMarkup(React.createElement(IntegrationBoundaryTable, { entries: [...customerAdministrationContract] }));
  // Since DEMO-11 every listed capability has a backend; none is shown as available before its gate.
  assert.doesNotMatch(boundaries, /Awaiting backend/); assert.match(boundaries, /Implemented · held/);
  const eligibility = renderToStaticMarkup(React.createElement(EligibilityPanel, { customer, floor: 2 }));
  assert.match(eligibility, /your platform account does not count/); assert.doesNotMatch(eligibility, /floor|tenant|contract/i);
});

test('search evidence export reports only server-returned citations and provenance', () => {
  const search = { status: 'verified', answer: null, citations: [{ record_id: 'r1', title: 'Policy\nA', excerpt: 'Text', source_version: 'v1', source_location: 'p. 2', content_sha256: 'abc' }] };
  const markdown = formatSearchEvidenceMarkdown({ query: 'permits', search, scope: '', exportedAt: '2026-12-09T00:00:00Z' });
  assert.match(markdown, /Server evidence status: verified/);
  assert.match(markdown, /### 1\. Policy A/);
  assert.match(markdown, /content_sha256: abc/);
  assert.doesNotMatch(markdown, /## Server answer/);
  assert.match(formatSearchEvidenceMarkdown({ query: 'x', search: { status: 'no-evidence', answer: null, citations: [] } }), /No answer is inferred/);
  assert.throws(() => formatSearchEvidenceMarkdown({ query: 'x', search: null }));
});

test('onboarding email: every approval path sends it (single, selected, organisation setup mode) and reports acceptance honestly', () => {
  const ui = readFileSync(new URL('../src/components/organisation-administration.tsx', import.meta.url), 'utf8');
  // One helper sends the onboarding email after an approved account change, wherever the approval happened.
  assert.equal((ui.match(/\/api\/customer-admin\/approvals\/\$\{requestId\}\/onboarding/g) ?? []).length, 1);
  assert.ok(!/fetch\(`\/api\/customer-admin\/approvals\/\$\{(data|item)\./.test(ui), 'no per-path copies of the email call');
  const selectedFn = ui.slice(ui.indexOf('async function approveSelected'), ui.indexOf('if (error) return <p className="ws-notice error"'));
  assert.match(selectedFn, /r\.setup === 'onboarding_email'/);
  assert.match(selectedFn, /await sendOnboarding\(row\.request_id\)/);
  assert.match(selectedFn, /temporary_password/);
  assert.match(ui, /await sendOnboarding\(item\.request_id\)/);
  assert.match(ui, /await sendOnboarding\(data\.request_id\)/);
  // Acceptance by the mail server is not reported as delivery; a failure says how to recover without support.
  assert.match(ui, /accepted by the mail server for delivery\. Arrival in the mailbox cannot be confirmed/);
  assert.match(ui, /request new sign-in details for this user \(a new onboarding email or a temporary password\)/);
  assert.ok(!/onboarding emails have been sent/.test(ui));
  assert.match(ui, /data-invitation-status/);
});
