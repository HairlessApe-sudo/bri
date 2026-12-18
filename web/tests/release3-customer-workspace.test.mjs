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

test('module access: administrators manage the structure, never reach knowledge or AI through their status', async () => {
  const { customerModules, visibleModules, moduleAccess, moduleState, stateExplanation, MODULE_STATES, stateLabels } = await import('../src/lib/customer-workspace.mjs');
  const features = ['modules', 'administration', 'structure', 'library'];
  const modules = visibleModules(customerModules, { features, administrator: true }).map((m) => moduleAccess(m, { administrator: true, features }));
  const byId = Object.fromEntries(modules.map((m) => [m.id, m]));
  const none = new Set();
  // Structure: administrators reach it through Administration, without organisation:read.
  assert.equal(byId.organisation.viaAdministration, true);
  assert.equal(byId.organisation.href, '/administration?tab=structure');
  assert.equal(byId.organisation.source, '/api/workspace/customer-admin/structure');
  assert.equal(moduleState(byId.organisation, { permissions: none, remote: { loading: false, error: null }, count: 3 }), MODULE_STATES.AVAILABLE);
  assert.equal(moduleState(byId.organisation, { permissions: none, remote: { loading: false, error: null }, count: 0 }), MODULE_STATES.EMPTY);
  assert.equal(stateLabels[MODULE_STATES.EMPTY].label, 'Ready to set up');
  // Library: enabled for the customer but not assigned to the person; the administrator is told how to request it.
  assert.equal(byId.library.viaAdministration, undefined);
  assert.equal(moduleState(byId.library, { permissions: none, customerEnabled: true }), MODULE_STATES.NO_PERMISSION);
  assert.match(stateExplanation(byId.library, MODULE_STATES.NO_PERMISSION, { administrator: true }), /does not give access to knowledge.*another administrator approves/);
  assert.equal(moduleState(byId.library, { permissions: none, customerEnabled: false }), MODULE_STATES.NOT_ENABLED);
  // BRI AI: shown while the service is off; enabled customer -> temporarily unavailable, otherwise not enabled.
  assert.ok(byId.ai, 'BRI AI card shown while its service is off');
  assert.equal(moduleState(byId.ai, { permissions: none, customerEnabled: true, serviceAvailable: false }), MODULE_STATES.UNAVAILABLE);
  assert.match(stateExplanation(byId.ai, MODULE_STATES.UNAVAILABLE), /enabled for your organisation but is not yet in service/);
  assert.equal(moduleState(byId.ai, { permissions: none, customerEnabled: false, serviceAvailable: false }), MODULE_STATES.NOT_ENABLED);
  assert.equal(moduleState(byId.ai, { permissions: new Set(['ai_question:ask']), customerEnabled: true, serviceAvailable: true }), MODULE_STATES.AVAILABLE);
  // Members: nothing through administration.
  const member = visibleModules(customerModules, { features, administrator: false }).map((m) => moduleAccess(m, { administrator: false, features }));
  assert.equal(member.find((m) => m.id === 'organisation').href, '/organization');
  assert.equal(moduleState(member.find((m) => m.id === 'organisation'), { permissions: none }), MODULE_STATES.NO_PERMISSION);
  // An administrator who also holds organisation:read keeps their own view.
  const own = moduleAccess(customerModules.find((m) => m.id === 'organisation'), { administrator: true, features, permissions: new Set(['organisation:read']) });
  assert.equal(own.href, '/organization');
  assert.equal(own.viaAdministration, undefined);
});

test('navigation: administrators get Organisation through Administration; knowledge stays permission-only', async () => {
  const { availableWorkspaces } = await import('../src/lib/workspace-registry.mjs');
  const context = { workspace: 'customer', modules: ['knowledge', 'ai'], authorization: { platform_administrator: false, customers: [{ tenant_id: 't', administrator: true, permissions: [] }] } };
  const nav = availableWorkspaces(context, ['modules', 'administration', 'structure', 'library'])[0].navigation;
  const ids = nav.map((n) => n.id);
  assert.deepEqual(ids, ['overview', 'organisation', 'administration']);
  assert.equal(nav.find((n) => n.id === 'organisation').href, '/administration?tab=structure');
  const member = availableWorkspaces({ ...context, authorization: { platform_administrator: false, customers: [{ tenant_id: 't', administrator: false, permissions: [] }] } }, ['modules', 'administration', 'structure', 'library'])[0].navigation;
  assert.deepEqual(member.map((n) => n.id), ['overview']);
});
