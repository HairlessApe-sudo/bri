import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as insight from '../src/lib/customer-insight.mjs';
import { onboardingSteps } from '../src/lib/customer-onboarding.mjs';
import { customerAdministrationContract } from '../src/lib/customer-administration.mjs';

const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
const node = (id, parentId, type = 'department', name = id) => ({ id, parentId, type, name, createdAt: '2026-12-11T10:00:00.000Z' });

test('structure tree: hierarchy, ordering, detached and cyclic nodes never vanish or loop', () => {
  const forest = insight.buildTree([node('team', 'dept', 'team', 'Team B'), node('root', null, 'root', 'Gemeente'), node('dept', 'root', 'department', 'Afdeling'),
    node('orphan', 'missing', 'team', 'Los'), node('x', 'y', 'team', 'X'), node('y', 'x', 'team', 'Y')]);
  assert.equal(forest[0].id, 'root');
  assert.equal(forest[0].children[0].id, 'dept');
  assert.equal(forest[0].children[0].children[0].id, 'team');
  const flat = []; const walk = n => { flat.push(n.id); n.children.forEach(walk); }; forest.forEach(walk);
  assert.deepEqual(flat.sort(), ['dept', 'orphan', 'root', 'team', 'x', 'y']);
  assert.ok(forest.find(n => n.id === 'orphan').detached);
  assert.deepEqual(insight.buildTree([]), []);
  assert.deepEqual(insight.structureSummary([node('a', null, 'root'), node('b', 'a'), node('c', 'a')]).map(s => [s.label, s.count]), [['Department', 2], ['Organisation root', 1]]);
  assert.equal(insight.nodeTypeLabel('functional_group'), 'Functional group');
  assert.equal(insight.nodeTypeLabel('regional_office'), 'Regional office');
});

test('audit helpers: filters cover exactly the platform lifecycle and onboarding events; references are short', () => {
  const types = insight.AUDIT_FILTERS.map(([v]) => v).filter(Boolean);
  assert.deepEqual(types.sort(), ['platform.client.activated', 'platform.client_admin.onboarding_issued', 'platform.client_admin.onboarding_sent',
    'platform.client_admin.prepared', 'platform.client_admin.recovery_prepared', 'platform.client_admin.suspended',
    'platform.customer.emergency_revision', 'platform.customer.entitlements_applied', 'platform.customer.linked',
    'platform.customer.module_disabled', 'platform.customer.module_enabled', 'platform.customer.provisioned',
    'platform.customer.reactivated', 'platform.customer.setup_mode_enabled', 'platform.customer.setup_mode_ended',
    'platform.customer.suspended', 'platform.tenant.created', 'tenant.client_admin.confirmed', 'tenant.client_admin.suspended']);
  assert.equal(insight.outcomeLabel('success', 'platform.client_admin.onboarding_sent'), 'Accepted by mail server');
  assert.equal(insight.outcomeLabel('failure', 'platform.client_admin.onboarding_sent'), 'Sending failed');
  // Amsterdam calendar days: winter (+01:00) and summer (+02:00); the end date is inclusive (next day's start).
  assert.equal(insight.amsterdamDayStart('2026-12-15'), '2026-12-14T23:00:00.000Z');
  assert.equal(insight.amsterdamDayStart('2026-07-01'), '2026-06-30T22:00:00.000Z');
  assert.equal(insight.amsterdamDayStart('2026-12-15', { nextDay: true }), '2026-12-15T23:00:00.000Z');
  for (const bad of ['2026-02-30', '15-12-2026', '', null, "2026-12-15'"]) assert.equal(insight.amsterdamDayStart(bad), null, String(bad));
  assert.equal(insight.shortId('c3333333-3333-4333-8333-333333333333'), 'c3333333');
  assert.match(insight.formatTimestamp('2026-12-11T10:00:00Z'), /11 Dec 2026/);
  const source = read('lib/platform-customers.ts');
  assert.match(source, /AUDIT_TYPES as readonly string\[\]\)\.includes\(e\.event_type/, 'unknown event types are rejected, never displayed');
  assert.match(source, /\['platform administrator', 'customer administrator'\]\.includes\(actor\.role/);
});

test('insight reads stay server-side, platform-gated and separately flagged', () => {
  const session = read('lib/navigation-session.ts');
  assert.match(session, /readCustomerStructure[\s\S]*?platform_administrator\) return null/);
  assert.match(session, /readCustomerAudit[\s\S]*?platform_administrator\) return null/);
  assert.match(session, /readPlatformAudit[\s\S]*?platform_administrator\) return null/);
  assert.match(session, /readAdministratorOptions[\s\S]*?platform_administrator\) return \[\]/);
  const lib = read('lib/platform-customers.ts');
  assert.match(lib, /insightEnabled = \(\) => process\.env\.BRI_UI_PLATFORM_INSIGHT === 'qualified'/);
  assert.match(lib, /^import 'server-only';/);
  const detail = read('app/(authenticated)/platform-administration/customers/[customerId]/page.tsx');
  assert.doesNotMatch(detail, /StructurePanel|readCustomerStructure/); // Release 2: structure left the platform view
  assert.doesNotMatch(detail, /AuditPanel|readCustomerAudit/);  // Release 2 completion: audit history has its own page
  const audit = read('app/(authenticated)/platform-administration/audit/page.tsx');
  assert.match(audit, /requireNavigationContext\('platform'\)/);
  assert.match(audit, /if \(!platformAuditEnabled\(\)\)/);
  assert.match(audit, /catch \{ unavailable = true; \}/);
  assert.match(lib, /platformAuditEnabled = \(\) => process\.env\.BRI_UI_PLATFORM_AUDIT === 'qualified'/);
  assert.match(lib, /PLATFORM_AUDIT_TYPES as readonly string\[\]\)\.includes\(e\.event_type/, 'unknown event types are rejected');
  assert.doesNotMatch(audit, /setup_url|token_hash/);
  const view = read('components/customer-insight.tsx');
  assert.doesNotMatch(view, /href="\/(?:knowledge|intelligence|sources|organization|users)/);
  assert.match(view, /grants no access to the customer’s workspace/);
});

test('contract table marks 0009 capabilities as implemented and held', () => {
  for (const id of ['customer-profile', 'customer-structure', 'customer-audit']) {
    assert.equal(customerAdministrationContract.find(e => e.id === id)?.state, 'implemented-held', id);
  }
});

test('onboarding progress shows prepared accounts when reported', () => {
  const steps = onboardingSteps({ activation: 'not-activated', eligibility: 'below-floor', eligibleCount: 1, requiredCount: 2, preparedCount: 2 }, {});
  assert.match(steps[2].detail, /2 prepared so far\. 1 of 2 eligible now\./);
});
