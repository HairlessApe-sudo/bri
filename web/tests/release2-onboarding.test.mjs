import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ACCOUNT_SETUP, accountSetupRequired, completeBriAuth } from '../src/lib/auth-flow.mjs';
import { onboardingPath, parseAdministratorAccounts, parseAdministratorRows, parseProvisioningReceipt, passwordAcceptable } from '../src/lib/customer-onboarding-client.mjs';
import { customerOnboardingUrl } from '../src/lib/backend-proxy.mjs';

const row = (n, method = 'temporary_password') => ({ email: `admin${n}@brstudios.nl`, firstName: `First${n}`, lastName: `Last${n}`, method });
const read = path => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

test('administrator rows: at least two at first preparation, more allowed, distinct emails, names required', () => {
  assert.throws(() => parseAdministratorRows([row(1)]), /at least two/);
  assert.equal(parseAdministratorRows([row(1)], { existingCount: 2 }).administrators.length, 1);
  assert.equal(parseAdministratorRows([row(1), row(2), row(3), row(4)]).administrators.length, 4);
  assert.throws(() => parseAdministratorRows([row(1), { ...row(2), email: 'ADMIN1@brstudios.nl' }]), e => e.field === '1.email');
  assert.throws(() => parseAdministratorRows([row(1), { ...row(2), firstName: '' }]), e => e.field === '1.firstName');
  assert.throws(() => parseAdministratorRows([row(1), { ...row(2), email: 'not-an-email' }]), e => e.field === '1.email');
  assert.throws(() => parseAdministratorRows([row(1), row(2, 'invitation')], { invitations: false }), e => e.field === '1.method');
  assert.throws(() => parseAdministratorRows(Array.from({ length: 21 }, (_, i) => row(i))), /between 1 and 20/);
  const payload = parseAdministratorRows([row(1), row(2, 'invitation')]);
  assert.deepEqual(Object.keys(payload.administrators[0]).sort(), ['email', 'first_name', 'last_name', 'method']);
});

test('provisioning receipt: exact accounts, temporary password only for that setup', () => {
  const requested = parseAdministratorRows([row(1), row(2, 'invitation'), row(3)]).administrators;
  const body = { status: 'pending', administrators: [
    { email: 'admin1@brstudios.nl', first_name: 'First1', last_name: 'Last1', setup: 'temporary_password', temporary_password: 'Abcdefgh1234!xyz', principal_id: 'p1' },
    { email: 'admin2@brstudios.nl', first_name: 'First2', last_name: 'Last2', setup: 'invitation_sent', principal_id: 'p2' },
    { email: 'admin3@brstudios.nl', first_name: 'First3', last_name: 'Last3', setup: 'existing_account', principal_id: 'p3' }] };
  const parsed = parseProvisioningReceipt(201, body, requested);
  assert.equal(parsed.length, 3);
  assert.equal(parsed[0].temporaryPassword, 'Abcdefgh1234!xyz');
  assert.equal(parsed[2].temporaryPassword, undefined);
  assert.equal(parseProvisioningReceipt(201, { ...body, administrators: body.administrators.slice(0, 2) }, requested), null);
  const leaked = structuredClone(body); leaked.administrators[1].temporary_password = 'Abcdefgh1234!xyz';
  assert.equal(parseProvisioningReceipt(201, leaked, requested), null);
  assert.equal(parseProvisioningReceipt(200, body, requested), null);
});

test('administrator list parsing and fixed backend paths', () => {
  const rows = parseAdministratorAccounts([{ principal_id: '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f', email: 'a@b.nl', first_name: 'A', last_name: 'B', stage: 'invitation_sent', eligible: false }]);
  assert.equal(rows[0].name, 'A B');
  assert.equal(parseAdministratorAccounts([{ principal_id: 'x', stage: 'unknown', eligible: false }]), null);
  const p = '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f';
  assert.equal(onboardingPath('administrators', 'tenant-brs'), '/v1/platform/customers/tenant-brs/administrators');
  assert.equal(onboardingPath('invitation', 'tenant-brs', p), `/v1/platform/customers/tenant-brs/administrators/${p}/invitation`);
  assert.equal(onboardingPath('invitation', 'tenant-brs', '../x'), null);
  assert.equal(onboardingPath('administrators', 'Tenant-X'), null);
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', NODE_ENV: 'production' };
  assert.equal(customerOnboardingUrl(`/v1/platform/customers/tenant-brs/administrators/${p}/temporary-password`, env), `https://api.example.test/v1/platform/customers/tenant-brs/administrators/${p}/temporary-password`);
  assert.equal(customerOnboardingUrl('/v1/account/initial-password', env), 'https://api.example.test/v1/account/initial-password');
  assert.throws(() => customerOnboardingUrl('/v1/users', env));
  assert.throws(() => customerOnboardingUrl('/v1/platform/customers/tenant-brs/administrators/x/invitation', env));
});

test('account setup: required after authenticator enrolment, before any BRI session', async () => {
  assert.equal(accountSetupRequired({ bri_password_change_required: true }), true);
  assert.equal(accountSetupRequired({ bri_password_change_required: 'true' }), false);
  assert.equal(accountSetupRequired(undefined), false);
  let started = 0;
  const startSession = async () => { started += 1; };
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession, setupRequired: true }), ACCOUNT_SETUP);
  assert.equal(started, 0);
  assert.equal(await completeBriAuth({ currentLevel: 'aal1', nextLevel: 'aal1', hasVerifiedTotp: false, startSession, setupRequired: true }), '/auth/mfa/enroll');
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession }), '/workspace');
  assert.equal(started, 1);
  assert.equal(passwordAcceptable('short1A'), false);
  assert.equal(passwordAcceptable('alllowercase123'), false);
  assert.equal(passwordAcceptable('Mixed-Case-Pass1'), true);
});

test('onboarding interface: no provider identifiers or developer terms; review then confirm; structure removed', () => {
  const ui = read('components/customer-onboarding-forms.tsx') + read('components/customer-onboarding-wizard.tsx') + read('components/account-setup-form.tsx')
    + read('app/(authenticated)/platform-administration/customers/[customerId]/page.tsx');
  const visible = ui.replace(/createSupabaseBrowserClient|@\/lib\/supabase\/browser/g, '');
  assert.doesNotMatch(visible, /Supabase|UUID|user ID|provider_user_id/);
  assert.match(ui, /Review changes/);
  assert.match(ui, /Confirm changes/);
  assert.match(ui, /Add administrator/);
  assert.doesNotMatch(ui, /Review preparation|Root name|Organisation root/);
  assert.doesNotMatch(read('app/(authenticated)/platform-administration/customers/[customerId]/page.tsx'), /StructurePanel|\['structure'/);
  // Approved onboarding status window stays.
  assert.match(read('app/(authenticated)/platform-administration/customers/[customerId]/page.tsx'), /<OnboardingStepper steps=\{onboardingSteps\(customer, flags\)\} \/>/);
});
