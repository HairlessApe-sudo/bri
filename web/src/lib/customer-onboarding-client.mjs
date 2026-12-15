// Release 2: customer administrator provisioning (browser + route handlers). No provider identifiers,
// no technical terms in user-facing text. The BRI API and database authorize and validate again.

export const ONBOARDING_FLAG = 'BRI_UI_CUSTOMER_ONBOARDING';
export const INVITATIONS_FLAG = 'BRI_UI_ADMIN_INVITATIONS';
export const MAX_ADMINISTRATORS = 20;
export const MAX_ONBOARDING_BODY = 16 * 1024;
export const PLATFORM_FRESHNESS_SECONDS = 3540; // 60-minute window, one minute of margin

export function onboardingEnabled(env = process.env) { return env[ONBOARDING_FLAG] === 'qualified'; }
export function invitationsEnabled(env = process.env) { return onboardingEnabled(env) && env[INVITATIONS_FLAG] === 'qualified'; }

export class OnboardingInputError extends Error {
  constructor(message, field) { super(message); this.name = 'OnboardingInputError'; this.field = field; }
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const NAME = /^[^\p{Cc}\p{Cf}\p{Zl}\p{Zp}]{1,80}$/u;
const METHODS = new Set(['invitation', 'temporary_password']);

// rows: [{ email, firstName, lastName, method }]; existingCount: administrators already prepared.
export function parseAdministratorRows(rows, { existingCount = 0, invitations = true } = {}) {
  if (!Array.isArray(rows) || rows.length < 1 || rows.length > MAX_ADMINISTRATORS) {
    throw new OnboardingInputError(`Add between 1 and ${MAX_ADMINISTRATORS} administrators.`);
  }
  if (existingCount === 0 && rows.length < 2) throw new OnboardingInputError('A new customer needs at least two administrator accounts.');
  const seen = new Set();
  const administrators = rows.map((row, index) => {
    const email = String(row?.email ?? '').trim();
    const firstName = String(row?.firstName ?? '').trim();
    const lastName = String(row?.lastName ?? '').trim();
    const method = row?.method;
    if (!NAME.test(firstName)) throw new OnboardingInputError('Enter a first name.', `${index}.firstName`);
    if (!NAME.test(lastName)) throw new OnboardingInputError('Enter a last name.', `${index}.lastName`);
    if (email.length > 254 || !EMAIL.test(email)) throw new OnboardingInputError('Enter a valid email address.', `${index}.email`);
    if (seen.has(email.toLowerCase())) throw new OnboardingInputError('Each administrator needs a different email address.', `${index}.email`);
    seen.add(email.toLowerCase());
    if (!METHODS.has(method) || (method === 'invitation' && !invitations)) throw new OnboardingInputError('Choose how the account is set up.', `${index}.method`);
    return { email, first_name: firstName, last_name: lastName, method };
  });
  return { administrators };
}

// Exact server receipt for provisioning; temporary passwords only for that setup.
export function parseProvisioningReceipt(status, body, requested) {
  if (status !== 201 || !body || body.status !== 'pending' || !Array.isArray(body.administrators)
      || body.administrators.length !== requested.length) return null;
  const out = [];
  for (const [index, a] of body.administrators.entries()) {
    const want = requested[index];
    if (!a || typeof a.email !== 'string' || a.email.toLowerCase() !== want.email.toLowerCase()
        || !['invitation_sent', 'temporary_password', 'existing_account'].includes(a.setup)
        || typeof a.principal_id !== 'string') return null;
    if ((a.setup === 'temporary_password') !== (typeof a.temporary_password === 'string' && a.temporary_password.length >= 12)) return null;
    out.push({ email: a.email, name: `${a.first_name ?? want.first_name} ${a.last_name ?? want.last_name}`.trim(),
               setup: a.setup, principalId: a.principal_id, ...(a.temporary_password ? { temporaryPassword: a.temporary_password } : {}) });
  }
  return out;
}

export const SETUP_LABELS = Object.freeze({
  invitation_sent: 'Invitation sent',
  temporary_password: 'Temporary password issued',
  existing_account: 'Existing account — signs in with its own password',
});

export const STAGES = Object.freeze({
  invitation_sent: { label: 'Invitation sent', tone: 'pending', next: 'Waiting for the administrator to open the invitation, set up the authenticator and choose a password.' },
  password_change_required: { label: 'Password change required', tone: 'pending', next: 'The administrator signs in with the temporary password, sets up the authenticator and chooses a new password.' },
  awaiting_confirmation: { label: 'Awaiting confirmation', tone: 'pending', next: 'The administrator signs in and confirms their administrator access.' },
  eligible: { label: 'Eligible', tone: 'positive', next: 'Counts towards the two-administrator minimum.' },
  confirmation_expired: { label: 'Confirmation required again', tone: 'warning', next: 'Access, password or authenticator changed; the administrator confirms again.' },
});

export function parseAdministratorAccounts(body) {
  if (!Array.isArray(body) || body.length > 200) return null;
  const rows = [];
  for (const a of body) {
    if (!a || typeof a.principal_id !== 'string' || !Object.hasOwn(STAGES, a.stage) || typeof a.eligible !== 'boolean') return null;
    const name = [a.first_name, a.last_name].filter(v => typeof v === 'string' && v).join(' ');
    rows.push({ principalId: a.principal_id, email: typeof a.email === 'string' ? a.email : '', name, stage: a.stage,
                eligible: a.eligible, invitedAt: a.invited_at ?? null, lastSignInAt: a.last_sign_in_at ?? null });
  }
  return rows;
}

export const onboardingOutcomes = Object.freeze({
  prepared: 'Administrators prepared. Share any temporary password securely; it is shown only now.',
  resent: 'Invitation sent again.',
  reissued: 'New temporary password issued. Share it securely; it is shown only now.',
  denied: 'Not allowed. Confirm your platform authority and verify your authenticator, then try again.',
  conflict: 'An account is already in use by BRI, has already signed in, or is not waiting for setup. Nothing was changed for it.',
  provider: 'The sign-in service did not accept the request. Nothing is reported as done; check the administrator list before retrying.',
  'not-enabled': 'This account setup method is not enabled yet.',
  session: 'Your session has ended. Sign in again.',
  invalid: 'The request was rejected as invalid.',
  unavailable: 'BRI could not complete the request. Nothing is reported as done; check the administrator list before retrying.',
});

export function onboardingOutcomeForStatus(status) {
  return status === 401 ? 'session' : status === 403 ? 'denied' : status === 404 ? 'not-enabled' : status === 409 ? 'conflict'
    : status === 422 ? 'invalid' : status === 502 ? 'provider' : 'unavailable';
}

const TENANT = /^tenant-[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export function onboardingPath(operation, tenantId, principalId) {
  if (!TENANT.test(String(tenantId))) return null;
  if (operation === 'administrators') return `/v1/platform/customers/${tenantId}/administrators`;
  if (!UUID.test(String(principalId))) return null;
  if (operation === 'invitation') return `/v1/platform/customers/${tenantId}/administrators/${principalId}/invitation`;
  if (operation === 'temporary-password') return `/v1/platform/customers/${tenantId}/administrators/${principalId}/temporary-password`;
  return null;
}

export const PASSWORD_RULE = 'At least 12 characters, with upper- and lower-case letters and a digit.';
export function passwordAcceptable(value) {
  return typeof value === 'string' && value.length >= 12 && value.length <= 128 && /[a-z]/.test(value) && /[A-Z]/.test(value)
    && /\d/.test(value) && !/[\p{Cc}]/u.test(value);
}
