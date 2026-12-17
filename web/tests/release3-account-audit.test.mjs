import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { applicationRoles, cleanName, displayName, initials, passwordChangeError, profileNames, validateProfile } from '../src/lib/account-profile.mjs';
import { COLUMNS, amsterdamTime, auditCsv, csvField, exportFileName, utcTime } from '../src/lib/audit-export.mjs';
import { outcomeLabel } from '../src/lib/customer-insight.mjs';

const source = (p) => readFileSync(new URL('../src/' + p, import.meta.url), 'utf8');

test('names are validated, trimmed and fall back without exposing identifiers', () => {
  assert.equal(cleanName('  Lina   de Vries '), 'Lina de Vries');
  for (const bad of ['', '   ', 'a\u0000b', 'x'.repeat(81), 'a‎b', 7, null]) assert.equal(cleanName(bad), null);
  assert.deepEqual(profileNames({ first_name: 'Lina', last_name: 'de Vries', other: 'x' }), { firstName: 'Lina', lastName: 'de Vries' });
  assert.deepEqual(profileNames(null), { firstName: '', lastName: '' });
  assert.equal(displayName({ firstName: 'Lina', lastName: 'de Vries', email: 'l@x.nl' }), 'Lina de Vries');
  assert.equal(displayName({ email: 'lina.devries@brstudios.nl' }), 'lina.devries');
  assert.equal(displayName({}), 'Your account');
  assert.equal(initials({ firstName: 'lina', lastName: 'de Vries' }), 'LD');
  assert.equal(initials({ email: 'owner@x.nl' }), 'O');
  assert.equal(initials({}), '?');
  assert.deepEqual(validateProfile({ firstName: ' Ann ', lastName: 'Lee' }), { value: { first_name: 'Ann', last_name: 'Lee' } });
  assert.equal(validateProfile({ firstName: '', lastName: 'Lee' }).field, 'firstName');
  assert.equal(validateProfile({ firstName: 'Ann', lastName: '\u0007' }).field, 'lastName');
});

test('roles come from the server-resolved context', () => {
  assert.deepEqual(applicationRoles({ authorization: { platform_administrator: true, customers: [] } }), ['BRS platform administrator']);
  assert.deepEqual(applicationRoles({ authorization: { platform_administrator: false, customers: [{ administrator: true, permissions: [] }] } }), ['Organisation administrator']);
  assert.deepEqual(applicationRoles({ authorization: { platform_administrator: false, customers: [{ administrator: false, permissions: [] }] } }), ['Member']);
  assert.deepEqual(applicationRoles(undefined), []);
});

test('password-change errors are plain language and never echo provider detail', () => {
  assert.match(passwordChangeError({ code: 'invalid_credentials' }), /current password is not correct/);
  assert.match(passwordChangeError({ code: 'same_password' }), /different/);
  assert.match(passwordChangeError({ code: 'weak_password' }), /too easy to guess/);
  assert.match(passwordChangeError({ code: 'mfa_verification_failed' }), /authenticator code/);
  assert.match(passwordChangeError({ code: 'reauthentication_needed' }), /sign out and sign in again/);
  assert.match(passwordChangeError({ status: 429 }), /Too many attempts/);
  assert.equal(passwordChangeError(new Error('PRIVATE provider text')).includes('PRIVATE'), false);
});

test('the sidebar and My Account show no technical detail or account identifier', () => {
  const shell = source('components/app-shell.tsx'), account = source('components/account-settings.tsx'), page = source('app/(authenticated)/(identity)/account/page.tsx');
  for (const text of [shell, account, page]) assert.doesNotMatch(text, /ACCESS MODEL|Server-resolved|Account reference|identity\.id|Supabase Auth|Supabase user|FastAPI|PostgreSQL/);
  assert.match(shell, /account-name/); assert.match(shell, /href="\/account"/);
  assert.doesNotMatch(account, /SUPABASE_ADMIN|service_role|initial-password/, 'self-service uses only the user’s own session');
  assert.match(account, /signInWithPassword/); assert.match(account, /verifyTotpCode\(auth\.mfa, code\)/); assert.match(account, /updateUser\(\{ password, current_password: current \}\)/);
  assert.match(account, /persistSession: false/);
});

test('CSV fields are quoted and protected against formula injection', () => {
  assert.equal(csvField('plain'), '"plain"');
  assert.equal(csvField('say "hi"'), '"say ""hi"""');
  for (const danger of ['=1+1', '+31', '-2', '@SUM(A1)', '\tx', '\rx']) assert.match(csvField(danger), /^"'/);
  assert.equal(csvField('=HYPERLINK("http://x")'), `"'=HYPERLINK(""http://x"")"`);
  assert.equal(csvField(null), '""');
  assert.equal(csvField('a\u0000b'), '"ab"');
});

test('CSV has headings, consistent timestamps and only the event fields', () => {
  const events = [{ id: 'e1', at: '2026-12-16T13:52:44.936Z', type: 'platform.client_admin.onboarding_sent', label: 'Onboarding emails sent', outcome: 'success',
    actorRole: 'platform administrator', customer: { tenantId: 'tenant-brs', name: '=Black Raven Studios' },
    administrator: { principalId: '00000000-0000-0000-0000-000000000001', name: 'Lina de Vries', email: 'lina@brstudios.nl' } },
    { id: 'e2', at: '2026-07-01T10:00:00Z', type: 'platform.tenant.activated', label: 'Customer activated', outcome: 'denied',
      actorRole: 'customer administrator', customer: { tenantId: 'tenant-x', name: 'X' }, administrator: null }];
  const csv = auditCsv(events, outcomeLabel);
  assert.ok(csv.startsWith('﻿"Date and time (Amsterdam)"'));
  const lines = csv.slice(1).trimEnd().split('\r\n');
  assert.equal(lines.length, 3);
  assert.equal(lines[0], COLUMNS.map((c) => `"${c}"`).join(','));
  assert.equal(lines[1], `"2026-12-16 14:52:44 +01:00","2026-12-16T13:52:44Z","'=Black Raven Studios","Onboarding emails sent","Lina de Vries","lina@brstudios.nl","Platform administrator","Accepted by mail server"`);
  assert.equal(lines[2], `"2026-07-01 12:00:00 +02:00","2026-07-01T10:00:00Z","X","Customer activated","","","Customer administrator","Denied"`);
  assert.doesNotMatch(csv, /tenant-brs|00000000-0000|e1|e2/, 'no internal identifiers');
  assert.equal(amsterdamTime('nonsense'), ''); assert.equal(utcTime('nonsense'), '');
  assert.match(exportFileName(new Date('2026-12-16T13:52:44Z'), 'range'), /^bri-audit-period-20261216-1452\.csv$/);
});

test('the export route keeps platform-only authorization and the API as the source of events', () => {
  const route = source('app/api/platform/audit/export/route.ts');
  assert.match(route, /platform_administrator/); assert.match(route, /readPlatformAudit/); assert.match(route, /EXPORT_LIMIT/);
  assert.match(route, /'cache-control': 'no-store'/);
  assert.doesNotMatch(route, /setup_url|token_hash|password/i);
});
