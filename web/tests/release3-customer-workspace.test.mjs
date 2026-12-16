import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { availableWorkspaces, parseWorkspaceContext } from '../src/lib/workspace-registry.mjs';
import { CONNECTION, MODULE_STATES, connectionStatus, customerModules, moduleState, shouldLoad, stateExplanation, visibleModules } from '../src/lib/customer-workspace.mjs';
import { errorMessageForStatus } from '../src/lib/client-errors.mjs';

const source = (p) => readFileSync(new URL('../src/' + p, import.meta.url), 'utf8');
const customer = (permissions = [], extra = {}) => ({ workspace: 'customer', ...extra,
  authorization: { platform_administrator: false, customers: [{ tenant_id: 'brs', administrator: true, permissions }] } });
const byId = Object.fromEntries(customerModules.map((m) => [m.id, m]));

test('the customer context carries the organisation name strictly and only as presentation', () => {
  assert.deepEqual(parseWorkspaceContext(customer([], { organisation: { name: ' Black Raven Studios ' } })).organisation, { name: 'Black Raven Studios' });
  assert.equal(parseWorkspaceContext(customer()).organisation, undefined);
  for (const organisation of [{ name: '' }, { name: 'x'.repeat(161) }, { name: 'a\u0000b' }, { name: 'ok', tenant_id: 'brs' }, { name: 7 }, null])
    assert.throws(() => parseWorkspaceContext(customer([], { organisation })));
  const platform = { workspace: 'platform', organisation: { name: 'X' }, noordlicht: { activation: 'activated', eligibility: 'meets-floor' }, authorization: { platform_administrator: true, customers: [] } };
  assert.throws(() => parseWorkspaceContext(platform), 'platform contexts never carry a customer organisation');
});

test('the customer workspace is "My Workspace" and platform administration is labelled as BRS', () => {
  const [mine] = availableWorkspaces(parseWorkspaceContext(customer()));
  assert.equal(mine.name, 'My Workspace');
  assert.deepEqual(mine.navigation.map((n) => n.id), ['overview']);
  const registry = source('lib/workspace-registry.mjs');
  assert.match(registry, /name:'BRS Platform Administration'/);
  assert.doesNotMatch(registry, /Platform Workspace/);
});

test('unreleased modules are hidden; released modules are listed', () => {
  assert.deepEqual(visibleModules().map((m) => m.id), ['organisation', 'knowledge', 'account']);
  assert.equal(visibleModules().some((m) => m.id === 'decision-support'), false);
});

test('module data is never requested without the permission, so no denial is provoked', () => {
  assert.equal(shouldLoad(byId.organisation, new Set()), false);
  assert.equal(shouldLoad(byId.knowledge, new Set(['organisation:read'])), false);
  assert.equal(shouldLoad(byId.knowledge, new Set(['knowledge:read'])), true);
  assert.equal(shouldLoad(byId.knowledge, new Set(['knowledge:read']), false), false, 'a customer-disabled module never loads');
  assert.equal(shouldLoad(byId.account, new Set()), false);
});

test('the five availability states are distinguished', () => {
  const none = new Set(), read = new Set(['organisation:read']);
  assert.equal(moduleState(byId.organisation, { permissions: read, customerEnabled: false }), MODULE_STATES.NOT_ENABLED);
  assert.equal(moduleState(byId.organisation, { permissions: none }), MODULE_STATES.NO_PERMISSION);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: true } }), MODULE_STATES.LOADING);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: false, error: Object.assign(new Error('x'), { status: 503 }) } }), MODULE_STATES.UNAVAILABLE);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: false, error: new TypeError('network') } }), MODULE_STATES.UNAVAILABLE);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: false, error: Object.assign(new Error('x'), { status: 403 }) } }), MODULE_STATES.NO_PERMISSION);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: false, error: null }, count: 0 }), MODULE_STATES.EMPTY);
  assert.equal(moduleState(byId.organisation, { permissions: read, remote: { loading: false, error: null }, count: 4 }), MODULE_STATES.AVAILABLE);
  assert.equal(moduleState(byId.account, { permissions: none }), MODULE_STATES.AVAILABLE);
});

test('explanations are meaningful and expose no internal authorisation or technology detail', () => {
  const all = Object.values(MODULE_STATES).flatMap((state) => visibleModules().flatMap((m) => [true, false].map((administrator) => stateExplanation(m, state, { administrator }))));
  const text = all.join(' ') + ' ' + [401, 403, 404, 500, 503, 418].map(errorMessageForStatus).join(' ');
  assert.doesNotMatch(text, /development|identity and scope|tenant|grant|permission:|organisation:read|knowledge:read|FastAPI|PostgreSQL|Supabase|API|HTTP|RLS|role_|scope/i);
  assert.match(stateExplanation(byId.organisation, MODULE_STATES.NO_PERMISSION, { administrator: true }), /Contact Black Raven Studios support/);
  assert.match(stateExplanation(byId.organisation, MODULE_STATES.NO_PERMISSION, { administrator: false }), /administrators/);
  assert.match(stateExplanation(byId.knowledge, MODULE_STATES.EMPTY), /Approved knowledge/);
  assert.doesNotMatch(text + customerModules.map((m) => [m.title, m.summary, m.noPermission, m.empty?.title, m.empty?.next].join(' ')).join(' '), /release|\bR\d/i, 'no internal release references');
});

test('connection status maps to green, amber and red without backend names', () => {
  assert.equal(connectionStatus({ loading: true }), CONNECTION.CONNECTING);
  assert.equal(connectionStatus({ loading: false, data: { status: 'ok' } }), CONNECTION.CONNECTED);
  assert.equal(connectionStatus({ loading: false, error: Object.assign(new Error(), { status: 503 }) }), CONNECTION.DEGRADED);
  assert.equal(connectionStatus({ loading: false, error: new TypeError('offline'), failures: 1 }), CONNECTION.DEGRADED);
  assert.equal(connectionStatus({ loading: false, error: new TypeError('offline'), failures: 3 }), CONNECTION.ERROR);
  assert.equal(connectionStatus({ loading: false, error: Object.assign(new Error(), { status: 500 }) }), CONNECTION.ERROR);
  assert.equal(connectionStatus({ loading: false, data: { status: 'degraded' } }), CONNECTION.DEGRADED);
  assert.deepEqual([CONNECTION.CONNECTED.tone, CONNECTION.CONNECTING.tone, CONNECTION.DEGRADED.tone, CONNECTION.ERROR.tone], ['positive', 'warning', 'warning', 'danger']);
  assert.doesNotMatch(JSON.stringify(CONNECTION), /FastAPI|PostgreSQL|API|database|backend/i);
});

test('customer-facing shell, overview and account carry no development or infrastructure wording', () => {
  for (const file of ['components/app-shell.tsx', 'components/customer-workspace.tsx', 'components/connection-status.tsx', 'app/(authenticated)/(identity)/account/page.tsx', 'app/(authenticated)/(workspace)/workspace/page.tsx'])
    assert.doesNotMatch(source(file), /FastAPI|PostgreSQL|Supabase Auth|development identity|identity and scope|Authorization is enforced/, file);
  assert.match(source('components/app-shell.tsx'), /theme-customer/);
  assert.match(source('app/(authenticated)/(workspace)/workspace/page.tsx'), /CustomerWorkspace/);
});
