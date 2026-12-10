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
