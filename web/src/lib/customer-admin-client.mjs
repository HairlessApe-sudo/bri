// Initial customer administrator preparation (DEMO-08/09 backend contract).
// POST /v1/platform/customers/{tenant_id}/initial-administrators
// Held until the dedicated bri_customer_admin_api installation is approved and
// BRI_UI_CUSTOMER_ADMIN_PREPARATION=qualified is set for the web server.
// The backend independently requires platform authority and TOTP within 15 minutes.

export const PREPARATION_FLAG = 'BRI_UI_CUSTOMER_ADMIN_PREPARATION';
export const PREPARATION_PATH = tenantId => `/v1/platform/customers/${tenantId}/initial-administrators`;
const TENANT = /^tenant-[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const MAILBOX = /^[^\s@]{1,64}@[^\s@]+\.[^\s@]+$/;
export const MAX_PREPARATION_BODY = 2048;

export class PreparationInputError extends Error {
  constructor(message, field) { super(message); this.name = 'PreparationInputError'; this.field = field; }
}

export function preparationEnabled(env = process.env) {
  return env[PREPARATION_FLAG] === 'qualified';
}

export function isPreparationTenant(value) { return typeof value === 'string' && TENANT.test(value); }

const keysExactly = (value, keys) => Boolean(value) && typeof value === 'object' && !Array.isArray(value)
  && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));

function target(value, slot) {
  if (!keysExactly(value, ['provider_user_id', 'mailbox'])) throw new PreparationInputError('Unexpected administrator fields', slot);
  const id = typeof value.provider_user_id === 'string' ? value.provider_user_id.trim().toLowerCase() : '';
  const mailbox = typeof value.mailbox === 'string' ? value.mailbox.trim() : '';
  if (!UUID.test(id)) throw new PreparationInputError('Enter the account’s Supabase user ID (UUID).', `${slot}.provider_user_id`);
  if (mailbox.length > 254 || !MAILBOX.test(mailbox)) throw new PreparationInputError('Enter the account email address.', `${slot}.mailbox`);
  return { provider_user_id: id, mailbox };
}

// Strict: exactly first/second, nothing the actor could use to claim identity, session or MFA.
export function parsePreparationPayload(value) {
  if (!keysExactly(value, ['first', 'second'])) throw new PreparationInputError('Exactly two administrator accounts are required');
  const first = target(value.first, 'first');
  const second = target(value.second, 'second');
  if (first.provider_user_id === second.provider_user_id) throw new PreparationInputError('Each administrator needs a separate account.', 'second.provider_user_id');
  if (first.mailbox.toLowerCase() === second.mailbox.toLowerCase()) throw new PreparationInputError('Each administrator needs a separate account email.', 'second.mailbox');
  return { first, second };
}

// Only a strict 201 receipt is reported as success.
export function parsePreparationReceipt(status, body) {
  if (status !== 201 || !keysExactly(body, ['status', 'principal_ids']) || body.status !== 'pending'
      || !Array.isArray(body.principal_ids) || body.principal_ids.length !== 2
      || !body.principal_ids.every(id => typeof id === 'string' && UUID.test(id.toLowerCase()))) {
    return null;
  }
  return { status: 'pending', principalIds: body.principal_ids.map(id => id.toLowerCase()) };
}

export const preparationOutcomes = Object.freeze({
  prepared: 'Prepared. Both administrator accounts are pending; they gain no access until they complete password and MFA setup and the customer is separately activated.',
  held: 'Initial administrator preparation is held in this environment pending installation approval.',
  'not-enabled': 'The BRI backend does not have customer administration enabled.',
  denied: 'Preparation was denied. Confirm platform authority and verify your authenticator (TOTP) within the last 15 minutes, then try again.',
  'session': 'Your session has ended. Sign in again.',
  invalid: 'The request was rejected as invalid. Check both accounts.',
  unavailable: 'BRI could not complete the request. Nothing is reported as prepared; check the customer status before retrying.',
});

export function preparationOutcomeForStatus(status) {
  if (status === 201) return 'prepared';
  if (status === 401) return 'session';
  if (status === 403) return 'denied';
  if (status === 404) return 'not-enabled';
  if (status === 400 || status === 422) return 'invalid';
  return 'unavailable';
}

// --- Customer lifecycle (create, activate, administrator self-confirmation) ---
// Held unless BRI_UI_CUSTOMER_LIFECYCLE=qualified; the API has its own gate.
export const LIFECYCLE_FLAG = 'BRI_UI_CUSTOMER_LIFECYCLE';
export function lifecycleEnabled(env = process.env) { return env[LIFECYCLE_FLAG] === 'qualified'; }

// Rejects control, bidi-override and zero-width/format characters (spoofable names).
const NAME_TEXT = /^[^\p{Cc}\p{Cf}\p{Zl}\p{Zp}]{2,120}$/u;
const SECTOR_TEXT = /^[^\p{Cc}\p{Cf}\p{Zl}\p{Zp}]{2,60}$/u;
export function parseCreationPayload(value) {
  if (!keysExactly(value, ['tenant_id', 'display_name', 'sector', 'root_name'])) throw new PreparationInputError('Unexpected customer fields');
  const out = {
    tenant_id: typeof value.tenant_id === 'string' ? value.tenant_id.trim() : '',
    display_name: typeof value.display_name === 'string' ? value.display_name.trim() : '',
    sector: typeof value.sector === 'string' ? value.sector.trim() : '',
    root_name: typeof value.root_name === 'string' ? value.root_name.trim() : '',
  };
  if (!isPreparationTenant(out.tenant_id) || out.tenant_id.includes('--')) throw new PreparationInputError('Use 4–60 lowercase letters, digits or single hyphens.', 'tenant_id');
  if (!NAME_TEXT.test(out.display_name)) throw new PreparationInputError('Enter a name of 2 to 120 characters.', 'display_name');
  if (!SECTOR_TEXT.test(out.sector)) throw new PreparationInputError('Enter a sector of 2 to 60 characters.', 'sector');
  if (!NAME_TEXT.test(out.root_name)) throw new PreparationInputError('Enter the organisation root name (2 to 120 characters).', 'root_name');
  return out;
}

export function parseCreationReceipt(status, body, tenant) {
  return status === 201 && keysExactly(body, ['tenant_id', 'status', 'reauthentication_required'])
    && body.tenant_id === tenant && body.status === 'created' && body.reauthentication_required === true
    ? { tenantId: tenant, reauthenticationRequired: true } : null;
}
export function parseActivationReceipt(status, body, tenant) {
  return status === 200 && keysExactly(body, ['tenant_id', 'status']) && body.tenant_id === tenant && body.status === 'activated'
    ? { tenantId: tenant } : null;
}
// Administrator recovery (0008): one replacement account, only while the customer has
// fewer standing administrator accounts than its minimum. Same account rules as preparation.
export function parseRecoveryPayload(value) {
  if (!keysExactly(value, ['provider_user_id', 'mailbox'])) throw new PreparationInputError('Unexpected administrator fields');
  return target(value, 'recovery');
}
export function parseRecoveryReceipt(status, body) {
  return status === 201 && keysExactly(body, ['principal_id', 'status', 'next']) && typeof body.principal_id === 'string'
    && UUID.test(body.principal_id.toLowerCase()) && body.status === 'pending' && body.next === 'administrator_confirmation'
    ? { principalId: body.principal_id.toLowerCase(), status: 'pending' } : null;
}
export function parseConfirmationReceipt(status, body) {
  return status === 200 && keysExactly(body, ['tenant_id', 'first_confirmation', 'eligibility'])
    && isPreparationTenant(body.tenant_id) && typeof body.first_confirmation === 'boolean' && body.eligibility === 'persistent'
    ? { tenantId: body.tenant_id, firstConfirmation: body.first_confirmation } : null;
}

export const lifecycleOutcomes = Object.freeze({
  created: 'Customer created with its organisational root and a two-administrator policy. For security, your current session ended because your platform authority changed. Sign in again to continue.',
  activated: 'Customer activated. Its administrators can now enter the customer workspace; knowledge access still requires explicit grants.',
  confirmed: 'Administrator access confirmed. You remain an eligible administrator until your access, password, authenticator or recovery codes change; the platform administrator can activate the customer once two administrators have confirmed.',
  conflict: 'Not possible in the current state.',
  'recovery-prepared': 'Replacement administrator prepared. The account gains administrator access only after it signs in with password and authenticator and confirms its own access.',
  'recovery-not-required': 'Either recovery is not required, because the customer still has its minimum number of administrator accounts (an administrator who is temporarily ineligible confirms their access again instead), or the account is unavailable or already assigned.',
  'below-minimum': 'At least two eligible customer administrators are required. Each must confirm their own access once after signing in with password and authenticator.',
  held: 'Customer lifecycle operations are held in this environment pending installation approval.',
  'not-enabled': 'The BRI backend does not have customer lifecycle operations enabled.',
  denied: 'Denied. Confirm your authority and verify your authenticator (TOTP) within the last 15 minutes, then try again.',
  session: 'Your session has ended. Sign in again.',
  invalid: 'The request was rejected as invalid.',
  unavailable: 'BRI could not complete the request. Nothing is reported as done; check the customer status before retrying.',
});

export function lifecycleOutcomeForStatus(status, operation) {
  if (status === 401) return 'session';
  if (status === 403) return 'denied';
  if (status === 404) return 'not-enabled';
  if (status === 409) return operation === 'activate' ? 'below-minimum' : operation === 'recover' ? 'recovery-not-required' : 'conflict';
  if (status === 400 || status === 422) return 'invalid';
  return 'unavailable';
}
