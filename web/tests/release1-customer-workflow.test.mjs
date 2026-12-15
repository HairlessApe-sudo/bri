import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { totpFreshness } from '../src/lib/auth-flow.mjs';
import { parseCreationReceipt, lifecycleOutcomes } from '../src/lib/customer-admin-client.mjs';

const now = 1_800_000_000;
const claims = (age, extra = {}) => ({ aal: 'aal2', amr: [{ method: 'password', timestamp: now - 3600 }, { method: 'totp', timestamp: now - age }], ...extra });

test('inline step-up: TOTP freshness uses the newest provider TOTP event with a one-minute margin', () => {
  assert.equal(totpFreshness(claims(60), now), 'fresh');
  assert.equal(totpFreshness(claims(840), now), 'fresh');
  assert.equal(totpFreshness(claims(841), now), 'stale');
  assert.equal(totpFreshness(claims(3000, { amr: [{ method: 'totp', timestamp: now - 3000 }, { method: 'mfa/totp', timestamp: now - 10 }] }), now), 'fresh');
  for (const bad of [null, {}, claims(10, { aal: 'aal1' }), { aal: 'aal2', amr: [{ method: 'password', timestamp: now }] },
                     { aal: 'aal2', amr: [{ method: 'totp', timestamp: 'x' }] }, { aal: 'aal2', amr: [{ method: 'totp', timestamp: now + 600 }] }]) {
    assert.equal(totpFreshness(bad, now), 'stale');
  }
});

test('creation receipt reports whether the session actually ended (no forced sign-out after 0010)', () => {
  const body = (value) => ({ tenant_id: 'tenant-brs', status: 'created', reauthentication_required: value });
  assert.deepEqual(parseCreationReceipt(201, body(false), 'tenant-brs'), { tenantId: 'tenant-brs', reauthenticationRequired: false });
  assert.deepEqual(parseCreationReceipt(201, body(true), 'tenant-brs'), { tenantId: 'tenant-brs', reauthenticationRequired: true });
  assert.equal(parseCreationReceipt(201, body('no'), 'tenant-brs'), null);
  assert.equal(parseCreationReceipt(201, body(false), 'tenant-other'), null);
  assert.equal(parseCreationReceipt(200, body(false), 'tenant-brs'), null);
  assert.doesNotMatch(lifecycleOutcomes.created, /session/i);
});

test('every sensitive customer administration submit goes through the inline authenticator step-up', () => {
  const forms = readFileSync(new URL('../src/components/customer-administration-forms.tsx', import.meta.url), 'utf8');
  const onboarding = readFileSync(new URL('../src/components/customer-onboarding-forms.tsx', import.meta.url), 'utf8');
  const wizard = readFileSync(new URL('../src/components/customer-onboarding-wizard.tsx', import.meta.url), 'utf8');
  for (const [source, path] of [[forms, '/activation`'], [forms, "'/api/customer-administrator/confirmation'"], [forms, '/recovery-administrators`'],
                                [onboarding, '/administrators`, \'POST\', review)'], [onboarding, "send(`${base}/${row.principalId}/${operation}`"]]) {
    const at = source.indexOf(path);
    assert.ok(at > 0, path);
    assert.match(source.slice(Math.max(0, at - 200), at), /withStepUp\(ensureFresh/, path);
  }
  assert.match(wizard, /withStepUp\(ensureFresh, \(\) => fetch\('\/api\/platform\/customers'/);
  assert.doesNotMatch(wizard + forms + onboarding, /session will end|creating the customer ends your current session/i);
});
