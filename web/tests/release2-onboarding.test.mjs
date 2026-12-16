import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ACCOUNT_SETUP, ADMINISTRATOR_CONFIRMATION, AWAITING_ACTIVATION, SafeAuthError, accountSetupRequired, authNotice, completeBriAuth } from '../src/lib/auth-flow.mjs';
import { TEMPLATES, escapeHtml, renderTemplate } from '../src/lib/email/templates.mjs';
import { buildOnboardingEmails, parseOnboardingIssue, readOnboardingMailConfig, sendOnboardingEmails, smtpFailure } from '../src/lib/email/onboarding-mail.mjs';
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
    { email: 'admin2@brstudios.nl', first_name: 'First2', last_name: 'Last2', setup: 'onboarding_email', principal_id: 'p2' },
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
  const rows = parseAdministratorAccounts([{ principal_id: '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f', email: 'a@b.nl', first_name: 'A', last_name: 'B', stage: 'password_change_required', eligible: false,
    onboarding: { status: 'submitted', last_sent_at: '2026-12-15T12:00:00+00:00', last_issued_at: '2026-12-15T11:59:58+00:00', submitted_count: 1 } }]);
  assert.equal(rows[0].name, 'A B');
  assert.deepEqual(rows[0].onboarding, { status: 'submitted', lastSentAt: '2026-12-15T12:00:00+00:00', lastIssuedAt: '2026-12-15T11:59:58+00:00', submittedCount: 1 });
  assert.equal(parseAdministratorAccounts([{ principal_id: 'x', stage: 'password_change_required', eligible: false, onboarding: { status: 'delivered' } }])[0].onboarding.status, 'none');
  assert.equal(parseAdministratorAccounts([{ principal_id: 'x', stage: 'invitation_sent', eligible: false }]), null);
  assert.equal(parseAdministratorAccounts([{ principal_id: 'x', stage: 'unknown', eligible: false }]), null);
  const p = '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f';
  assert.equal(onboardingPath('administrators', 'tenant-brs'), '/v1/platform/customers/tenant-brs/administrators');
  assert.equal(onboardingPath('onboarding', 'tenant-brs', p), `/v1/platform/customers/tenant-brs/administrators/${p}/onboarding`);
  assert.equal(onboardingPath('onboarding-outcome', 'tenant-brs', p), `/v1/platform/customers/tenant-brs/administrators/${p}/onboarding/outcome`);
  assert.equal(onboardingPath('invitation', 'tenant-brs', p), null);
  assert.equal(onboardingPath('onboarding', 'tenant-brs', '../x'), null);
  assert.equal(onboardingPath('administrators', 'Tenant-X'), null);
  const env = { BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'https://api.example.test', NODE_ENV: 'production' };
  assert.equal(customerOnboardingUrl(`/v1/platform/customers/tenant-brs/administrators/${p}/temporary-password`, env), `https://api.example.test/v1/platform/customers/tenant-brs/administrators/${p}/temporary-password`);
  assert.equal(customerOnboardingUrl('/v1/account/initial-password', env), 'https://api.example.test/v1/account/initial-password');
  assert.throws(() => customerOnboardingUrl('/v1/users', env));
  assert.equal(customerOnboardingUrl(`/v1/platform/customers/tenant-brs/administrators/${p}/onboarding/outcome`, env), `https://api.example.test/v1/platform/customers/tenant-brs/administrators/${p}/onboarding/outcome`);
  assert.throws(() => customerOnboardingUrl(`/v1/platform/customers/tenant-brs/administrators/${p}/invitation`, env));
  assert.throws(() => customerOnboardingUrl('/v1/platform/customers/tenant-brs/administrators/x/onboarding', env));
});

test('account setup: password first, then authenticator, then confirmation; never a BRI session before', async () => {
  assert.equal(accountSetupRequired({ bri_password_change_required: true }), true);
  assert.equal(accountSetupRequired({ bri_password_change_required: 'true' }), false);
  assert.equal(accountSetupRequired(undefined), false);
  let started = 0;
  const startSession = async () => { started += 1; };
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession, setupRequired: true }), ACCOUNT_SETUP);
  assert.equal(started, 0);
  // No authenticator yet: the password comes first (Release 2 feedback order).
  assert.equal(await completeBriAuth({ currentLevel: 'aal1', nextLevel: 'aal1', hasVerifiedTotp: false, startSession, setupRequired: true }), ACCOUNT_SETUP);
  // An existing authenticator is verified before the password can be changed.
  assert.equal(await completeBriAuth({ currentLevel: 'aal1', nextLevel: 'aal2', hasVerifiedTotp: true, startSession, setupRequired: true }), '/auth/mfa/challenge');
  // After password and authenticator, the API decides: an organisation user gets the workspace (Release 4) ...
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession, continueSetup: true }), '/workspace');
  assert.equal(started, 1);
  // ... and a prepared administrator, refused a session, continues at confirmation.
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, continueSetup: true,
    startSession: async () => { throw new SafeAuthError('account-ineligible'); } }), ADMINISTRATOR_CONFIRMATION);
  // Fully verified but no active BRI access yet (prepared administrator, organisation not active): onboarding, not an error.
  const refused = reason => async () => { throw new SafeAuthError(reason); };
  for (const reason of ['account-ineligible', 'no-tenant-access']) {
    assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession: refused(reason) }), ADMINISTRATOR_CONFIRMATION);
  }
  for (const reason of ['session-inactive', 'auth-unavailable', 'mfa-required']) {
    await assert.rejects(completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession: refused(reason) }),
      error => error.reason === reason);
  }
  assert.equal(await completeBriAuth({ currentLevel: 'aal2', nextLevel: 'aal2', hasVerifiedTotp: true, startSession }), '/workspace');
  assert.equal(started, 2);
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

const ORIGIN = 'https://bri.brstudios.nl';
const issueBody = (overrides = {}) => ({ reference: '5b0c0e0a-1111-4222-8333-444455556666', principal_id: '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f',
  email: 'ada@example.nl', first_name: 'Ada', last_name: 'de <Vries>', customer_name: 'Black Raven Studios', login_url: `${ORIGIN}/login`,
  setup_url: `${ORIGIN}/auth/account-setup?token_hash=${'ab12'.repeat(14)}&type=recovery`, expires_at: '2026-12-16T12:00:00+00:00', expires_in_hours: 24, ...overrides });
const mailEnv = { BRI_SMTP_HOST: 'smtp.strato.de', BRI_SMTP_PORT: '465', BRI_SMTP_USER: 'noreply@brstudios.nl', BRI_SMTP_PASSWORD: 'secret-not-real',
  BRI_MAIL_FROM: 'BRI <noreply@brstudios.nl>', BRI_SUPPORT_EMAIL: 'support@brstudios.nl', BRI_WEB_ORIGIN: ORIGIN };

test('mail configuration: BRS mail server over TLS, reported by variable name only', () => {
  const ready = readOnboardingMailConfig(mailEnv);
  assert.equal(ready.state, 'ready');
  assert.equal(ready.config.secure, true);  // 465: implicit TLS
  assert.equal(readOnboardingMailConfig({ ...mailEnv, BRI_SMTP_PORT: '587' }).config.secure, false);  // STARTTLS, required by the transport
  const missing = readOnboardingMailConfig({ ...mailEnv, BRI_SMTP_PASSWORD: '' });
  assert.deepEqual(missing, { state: 'incomplete', missing: ['BRI_SMTP_PASSWORD'] });
  assert.doesNotMatch(JSON.stringify(readOnboardingMailConfig({ ...mailEnv, BRI_MAIL_FROM: 'x\r\nBcc: a@b.c' })), /secret-not-real/);
  assert.deepEqual(readOnboardingMailConfig({ ...mailEnv, BRI_WEB_ORIGIN: 'http://bri.brstudios.nl' }).problems, ['BRI_WEB_ORIGIN']);
});

test('onboarding issue from the BRI API is accepted only in its exact form', () => {
  const principalId = '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f';
  assert.equal(parseOnboardingIssue(issueBody(), { principalId, origin: ORIGIN }).email, 'ada@example.nl');
  for (const bad of [issueBody({ setup_url: 'https://evil.example/auth/account-setup?token_hash=x' }), issueBody({ principal_id: 'other' }),
                     issueBody({ login_url: 'https://evil.example/login' }), { ...issueBody(), extra: 1 }, issueBody({ email: 'a@b' })]) {
    assert.equal(parseOnboardingIssue(bad, { principalId, origin: ORIGIN }), null);
  }
});

test('email templates: welcome without link or password, activation with the single-use link; branded, escaped', () => {
  assert.deepEqual(Object.keys(TEMPLATES).sort(), ['customer-administrator-activation', 'customer-administrator-welcome', 'customer-user-activation', 'customer-user-welcome']);
  const issue = parseOnboardingIssue(issueBody(), { principalId: '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f', origin: ORIGIN });
  const [welcome, activation] = buildOnboardingEmails(issue, readOnboardingMailConfig(mailEnv).config);
  assert.equal(welcome.subject, 'Welcome to BRI — administrator account for Black Raven Studios');
  for (const needle of ['Ada', 'Black Raven Studios', 'ada@example.nl', `${ORIGIN}/login`, 'Choose your own password', 'authenticator app', 'Confirm your administrator access', 'support@brstudios.nl']) {
    assert.ok(welcome.text.includes(needle), needle);
  }
  assert.doesNotMatch(welcome.html + welcome.text, /token_hash|account-setup/);   // the welcome carries no access link
  assert.equal(activation.subject, 'Activate your BRI account — Black Raven Studios');
  assert.ok(activation.html.includes(escapeHtml(issue.setupUrl)) && activation.text.includes(issue.setupUrl));
  assert.match(activation.text, /works once and expires after 24 hours/);
  assert.match(activation.text, /new onboarding instructions/);
  assert.match(welcome.html, /de &lt;Vries&gt;/); assert.doesNotMatch(welcome.html, /<Vries>/);
  for (const mail of [welcome, activation]) {
    assert.doesNotMatch(mail.html + mail.text, /password:\s*\S|temporary password|secret-not-real|<img|<script/i);
    assert.equal(mail.from, 'BRI <noreply@brstudios.nl>'); assert.equal(mail.replyTo, 'support@brstudios.nl'); assert.equal(mail.to, 'ada@example.nl');
    assert.doesNotMatch(mail.subject, /[\r\n]/);
  }
  assert.throws(() => renderTemplate('customer-administrator-activation', { ...issue, supportEmail: 'support@brstudios.nl', setupUrl: 'https://evil.example/x' }, { origin: ORIGIN }));
  assert.throws(() => renderTemplate('customer-administrator-activation', { ...issue, supportEmail: 'support@brstudios.nl', expiresInHours: 48 }, { origin: ORIGIN }));
  assert.throws(() => renderTemplate('password-recovery', {}));
});

test('sending: submitted only when both were accepted; partial and failed distinguished with the SMTP stage', async () => {
  const issue = parseOnboardingIssue(issueBody(), { principalId: '7d1f9a44-3c1b-4e5a-9b2c-1a2b3c4d5e6f', origin: ORIGIN });
  const config = readOnboardingMailConfig(mailEnv).config;
  const sent = [];
  assert.deepEqual(await sendOnboardingEmails(issue, config, async m => { sent.push(m.subject); return { accepted: [m.to] }; }),
    { result: 'submitted', accepted: 2, failure: null });
  assert.deepEqual(sent.map(s => s.split(' ')[0]), ['Welcome', 'Activate']);
  const attempts = [];
  const auth = Object.assign(new Error('Invalid login: 535 Authentication credentials invalid for noreply@brstudios.nl'), { code: 'EAUTH', responseCode: 535, command: 'AUTH PLAIN' });
  const failed = await sendOnboardingEmails(issue, config, async m => { attempts.push(m.subject); throw auth; });
  assert.deepEqual(failed, { result: 'failed', accepted: 0, failure: { stage: 'authentication', code: 'EAUTH', responseCode: 535 } });
  assert.equal(attempts.length, 1);
  assert.doesNotMatch(JSON.stringify(failed), /brstudios|credentials|Invalid/);  // never the server's reply text
  let n = 0;
  const partial = await sendOnboardingEmails(issue, config, async m => { if (n++) throw Object.assign(new Error('x'), { code: 'EMESSAGE', responseCode: 552, command: 'DATA' }); return { accepted: [m.to] }; });
  assert.deepEqual(partial, { result: 'partial', accepted: 1, failure: { stage: 'message', code: 'EMESSAGE', responseCode: 552 } });
  assert.equal((await sendOnboardingEmails(issue, config, async () => ({ accepted: [], rejected: ['ada@example.nl'] }))).failure.code, 'RECIPIENT_NOT_ACCEPTED');
  assert.equal((await sendOnboardingEmails({ ...issue, setupUrl: 'https://evil.example/x' }, config, async () => { throw new Error('never'); })).failure.stage, 'content');
});

test('SMTP failures map to a stage and sanitised codes only', () => {
  assert.deepEqual(smtpFailure({ code: 'EDNS' }), { stage: 'dns', code: 'EDNS', responseCode: null });
  assert.equal(smtpFailure({ code: 'ENOTFOUND' }).stage, 'dns');
  assert.equal(smtpFailure({ code: 'ECONNREFUSED' }).stage, 'tcp');
  assert.equal(smtpFailure({ code: 'ETIMEDOUT' }).stage, 'connection');
  assert.equal(smtpFailure({ code: 'ESOCKET', reason: 'self-signed certificate in certificate chain' }).stage, 'tls');
  assert.equal(smtpFailure({ code: 'EENVELOPE', responseCode: 550, command: 'RCPT TO' }).stage, 'envelope');
  assert.deepEqual(smtpFailure({ code: 'evil code; rm', responseCode: 9999 }), { stage: 'unknown', code: 'UNKNOWN', responseCode: null });
});

test('onboarding route: setup link never reaches the browser; outcome recorded; first-factor session only for account setup', () => {
  const route = read('lib/onboarding-route.ts');
  const send = route.slice(route.indexOf('export async function sendOnboardingInstructions'));
  assert.match(send, /readProxySessionToken\(supabase\.auth, true\)/);
  assert.match(send, /const receipt = \{ principalId, recorded, accepted: sent\.accepted, stage: sent\.failure\?\.stage \?\? null \}/);
  assert.doesNotMatch(send, /receipt = \{[^}]*(setup|issue\.|token|email)/i);
  for (const line of send.match(/console\.\w+\([^;]*;/g) ?? []) assert.doesNotMatch(line, /setupUrl|password|issue\.email|config\.(user|password)|token/, line);
  const check = route.slice(route.indexOf('export async function checkMailDelivery'));
  assert.match(check, /readProxySessionToken\(supabase\.auth, true\)/);
  assert.match(check, /platform_administrator !== true\) return onboardingReply\('denied', 403\)/);
  const transport = read('lib/email/transport.ts');
  assert.match(transport, /to: config\.support/);  // the test email goes only to the fixed support mailbox
  assert.match(transport, /rejectUnauthorized: true[\s\S]*rejectUnauthorized: true/);
  assert.match(read('app/api/account/initial-password/route.ts'), /allowFirstFactor: true/);
  assert.equal((route.match(/allowFirstFactor/g) ?? []).length, 2);
  assert.match(read('lib/email/transport.ts'), /^import 'server-only';/);
  assert.match(read('lib/email/transport.ts'), /rejectUnauthorized: true/);
  const setup = read('components/account-setup-form.tsx');
  assert.match(setup, /window\.history\.replaceState\(null, '', window\.location\.pathname\)/);
  assert.match(setup, /onClick=\{\(\) => void openLink\(\)\}/);  // the link is used only on an explicit click
  assert.match(setup, /verifyOtp\(\{ token_hash: token, type: 'recovery' \}\)/);
});

test('onboarding after the provider ends the session on password change; awaiting-activation status', () => {
  const setup = read('components/account-setup-form.tsx');
  // The provider logs the account out everywhere when an administrator call changes its password: sign in again.
  assert.match(setup, /signInWithPassword\(\{ email, password: chosen \}\)/);
  assert.match(setup, /router\.replace\('\/login\?reason=account-password-set'\)/);
  assert.match(authNotice('account-password-set'), /Your password is saved/);
  const session = read('lib/navigation-session.ts');
  assert.match(session, /if \(context\.reason === 'no-tenant-access'\) redirect\(AWAITING_ACTIVATION\)/);
  assert.equal(AWAITING_ACTIVATION, '/auth/administrator-confirmation?status=awaiting-activation');
  const page = read('app/auth/administrator-confirmation/page.tsx');
  assert.match(page, /status === 'awaiting-activation' \? <AwaitingActivation \/> : <AdministratorConfirmation/);
  assert.match(page, /if \(auth\.destination !== WORKSPACE_HOME\) redirect/);  // still requires password + TOTP sign-in
  const forms = read('components/customer-administration-forms.tsx');
  assert.match(forms, /awaiting activation/);
  assert.match(forms, /if \(session\.status === 201\) \{ window\.location\.assign\('\/workspace'\); return; \}/);
});
