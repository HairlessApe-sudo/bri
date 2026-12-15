// Platform Administration: customer administration presentation logic.
//
// Only one backend contract supports customers today: GET /v1/me/workspaces,
// which reports the current Noordlicht activation and administrator
// eligibility to a verified platform administrator. Everything else below is a
// clearly labelled integration boundary for the customer IAM work owned by
// Hermes. Nothing here performs, simulates or reports a customer operation.

export const ADMINISTRATOR_FLOOR = 2;

// Customers whose status the current supported contract reports. The tenant
// identifier matches the existing Noordlicht operator procedure.
export const CONTRACT_CUSTOMERS = Object.freeze([
  Object.freeze({
    id: 'noordlicht',
    name: 'Noordlicht',
    tenantId: 'tenant-synth-noordlicht',
    kind: 'Demonstration customer · fictional municipality',
    statusKey: 'noordlicht',
  }),
]);

export const activationLabels = Object.freeze({ activated: 'Activated', 'not-activated': 'Not activated' });
export const eligibilityLabels = Object.freeze({
  'meets-floor': 'At least two eligible administrators',
  'below-floor': 'Fewer than two eligible administrators',
  unavailable: 'Eligibility could not be confirmed',
});

// Paths marked awaiting-backend are proposals for the customer IAM owner to confirm.
// The generic browser proxy forwards none of these; initial-administrator
// preparation has its own held route handler (see customer-admin-client.mjs).
export const customerAdministrationContract = Object.freeze([
  { id: 'customer-directory', capability: 'Customer listing', method: 'GET', path: '/v1/platform/customers', state: 'implemented-held', note: 'Name, identifier, activation and administrator counts for every customer. Held until 0005 installation approval (BRI_CUSTOMER_DIRECTORY / BRI_UI_CUSTOMER_DIRECTORY).' },
  { id: 'customer-detail', capability: 'Customer details', method: 'GET', path: '/v1/platform/customers/{tenant_id}', state: 'implemented-held', note: 'Same fields for one customer. Held with the directory.' },
  { id: 'customer-create', capability: 'Customer creation', method: 'POST', path: '/v1/platform/customers', state: 'implemented-held', note: 'Creates the tenant, organisational root and two-administrator policy. The platform administrator does not become a member of the customer. Held until 0006 installation approval.' },
  { id: 'administrator-preparation', capability: 'Initial administrator preparation', method: 'POST', path: '/v1/platform/customers/{tenant_id}/initial-administrators', state: 'implemented-held', note: 'Backend operation delivered (DEMO-09). Held until the dedicated customer-administration database login is installed and qualified.' },
  { id: 'administrator-eligibility', capability: 'Administrator eligibility status', method: 'GET', path: '/v1/me/workspaces', state: 'available', note: 'Noordlicht only, via the platform workspace context.' },
  { id: 'customer-activation', capability: 'Customer activation', method: 'POST', path: '/v1/platform/customers/{tenant_id}/activation', state: 'implemented-held', note: 'One-way; requires two eligible administrators (each confirmed once). Held until 0006/0007 installation approval.' },
  { id: 'administrator-recovery', capability: 'Administrator recovery', method: 'POST', path: '/v1/platform/customers/{tenant_id}/recovery-administrators', state: 'implemented-held', note: 'Prepares one replacement account only while the customer is below its administrator minimum (0008). Held with the customer lifecycle.' },
  { id: 'customer-profile', capability: 'Organisation type, creation date, administrators prepared', method: 'GET', path: '/v1/platform/customers', state: 'implemented-held', note: 'Added to the directory response by 0009 platform customer insight. Held until 0009 installation approval (BRI_PLATFORM_INSIGHT / BRI_UI_PLATFORM_INSIGHT).' },
  { id: 'customer-structure', capability: 'Organisation structure (read-only)', method: 'GET', path: '/v1/platform/customers/{tenant_id}/structure', state: 'implemented-held', note: 'Unit names, types and hierarchy only. Held with 0009.' },
  { id: 'customer-audit', capability: 'Customer lifecycle audit history', method: 'GET', path: '/v1/platform/customers/{tenant_id}/audit', state: 'implemented-held', note: 'Lifecycle events with time, actor role and outcome; filter and pagination. Held with 0009.' },
  { id: 'administrator-confirmation', capability: 'Administrator self-confirmation', method: 'POST', path: '/v1/customer-administrator/confirmation', state: 'implemented-held', note: 'Performed by each prepared administrator after their own password and authenticator sign-in.' },
].map(Object.freeze));

export function contractEntry(id) {
  const entry = customerAdministrationContract.find(item => item.id === id);
  if (!entry) throw new Error(`Unknown customer administration capability: ${id}`);
  return entry;
}

// Build the listing strictly from the verified platform context.
export function customerDirectory(context) {
  if (!context || context.authorization?.platform_administrator !== true) return [];
  return CONTRACT_CUSTOMERS.flatMap(customer => {
    const status = context[customer.statusKey];
    if (!status) return [];
    return [{
      id: customer.id, name: customer.name, tenantId: customer.tenantId, kind: customer.kind,
      activation: status.activation, eligibility: status.eligibility,
      activationLabel: activationLabels[status.activation] ?? 'Unknown',
      eligibilityLabel: eligibilityLabels[status.eligibility] ?? 'Unknown',
      source: 'Live platform status',
    }];
  });
}

export function findCustomer(context, id) {
  return customerDirectory(context).find(customer => customer.id === id) ?? null;
}

// Readiness is presentation only: it never authorizes or performs activation.
export function activationReadiness(customer, { operationAvailable = false, freshnessMinutes = 15 } = {}) {
  if (!customer) return { state: 'unknown', summary: 'Customer status is unavailable.', checks: [] };
  const floor = customer.eligibility === 'meets-floor' ? 'met' : customer.eligibility === 'below-floor' ? 'unmet' : 'unknown';
  const checks = [
    { id: 'registered', label: 'Customer registered in BRI', state: 'met', detail: `${customer.name} is registered in BRI.` },
    { id: 'administrator-floor', label: `At least ${ADMINISTRATOR_FLOOR} eligible customer administrators`, state: floor,
      detail: floor === 'met' ? 'The minimum is met.' : floor === 'unmet' ? 'Prepare the remaining administrators and let them complete their account setup first.' : 'Eligibility could not be confirmed, so activation is not offered.' },
    operationAvailable
      ? { id: 'activation-endpoint', label: 'Activation available to you', state: 'met', detail: `Available to your platform account. If your last authenticator verification is older than ${freshnessMinutes} minutes, BRI asks for a new code when you activate.` }
      : { id: 'activation-endpoint', label: 'Activation available to you', state: 'pending-integration', detail: 'Activation has not been switched on for BRI yet.' },
  ];
  if (customer.activation === 'activated') {
    return { state: 'activated', summary: 'This customer is already activated.', checks };
  }
  const state = floor === 'met' ? (operationAvailable ? 'ready' : 'awaiting-integration') : floor === 'unmet' ? 'blocked' : 'unknown';
  const summary = state === 'ready'
    ? 'At least two administrators are eligible. You can activate this customer.'
    : state === 'awaiting-integration'
    ? 'The requirements are met, but activation has not been switched on for BRI yet.'
    : state === 'blocked' ? 'Activation is blocked: fewer than two customer administrators are eligible.'
      : 'BRI could not confirm whether this customer is ready for activation.';
  return { state, summary, checks };
}

const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i;
const CONTROL = /[\x00-\x1f\x7f-\x9f]/;
const SLUG = /^[a-z][a-z0-9-]{2,38}[a-z0-9]$/;
export const customerKinds = Object.freeze({ customer: 'Commercial customer', 'internal-development': 'Internal development customer' });

function text(value) { return typeof value === 'string' ? value.trim() : ''; }

export function validateCustomerDraft(input) {
  const draft = {
    displayName: text(input?.displayName), slug: text(input?.slug).toLowerCase(),
    kind: text(input?.kind), primaryContactEmail: text(input?.primaryContactEmail).toLowerCase(),
  };
  const errors = {};
  if (draft.displayName.length < 2 || draft.displayName.length > 120 || CONTROL.test(draft.displayName)) errors.displayName = 'Enter a name of 2 to 120 characters.';
  if (!SLUG.test(draft.slug) || draft.slug.includes('--')) errors.slug = 'Use 4 to 40 lowercase letters, digits or single hyphens, starting with a letter.';
  if (!Object.hasOwn(customerKinds, draft.kind)) errors.kind = 'Choose a customer type.';
  if (!EMAIL.test(draft.primaryContactEmail) || draft.primaryContactEmail.length > 254) errors.primaryContactEmail = 'Enter a valid contact email address.';
  if (CONTRACT_CUSTOMERS.some(c => c.id === draft.slug || c.tenantId === `tenant-${draft.slug}`)) errors.slug = 'This identifier is already used by an existing customer.';
  return { ok: Object.keys(errors).length === 0, errors, draft: { ...draft, proposedTenantId: draft.slug ? `tenant-${draft.slug}` : '' } };
}

export function validateAdministratorNominations(list) {
  const nominations = (Array.isArray(list) ? list : []).map(item => ({ displayName: text(item?.displayName), email: text(item?.email).toLowerCase() }));
  const errors = nominations.map(() => ({}));
  if (nominations.length < ADMINISTRATOR_FLOOR) return { ok: false, errors, form: `Prepare at least ${ADMINISTRATOR_FLOOR} administrator accounts.`, nominations };
  nominations.forEach((n, i) => {
    if (n.displayName.length < 2 || n.displayName.length > 120 || CONTROL.test(n.displayName)) errors[i].displayName = 'Enter a name of 2 to 120 characters.';
    if (!EMAIL.test(n.email) || n.email.length > 254) errors[i].email = 'Enter a valid email address.';
  });
  const seen = new Map();
  nominations.forEach((n, i) => {
    if (!n.email) return;
    if (seen.has(n.email)) errors[i].email = 'Each administrator needs a separate account (distinct email address).';
    else seen.set(n.email, i);
  });
  const ok = errors.every(e => Object.keys(e).length === 0);
  return { ok, errors, form: ok ? '' : 'Correct the highlighted fields.', nominations };
}

// A reviewable, explicitly unsubmitted document for the supported operator procedure.
export function onboardingDraftDocument({ customer, administrators = [], preparedAt = new Date().toISOString() }) {
  return {
    document: 'bri-customer-onboarding-draft',
    version: 1,
    status: 'draft-not-submitted',
    submitted: false,
    notice: 'Prepared in the BRI interface for review only. It does not create a customer, account, invitation, grant or activation.',
    prepared_at: preparedAt,
    customer: customer ?? null,
    administrators,
    requires: ['Owner approval', 'Supported customer IAM operation', `At least ${ADMINISTRATOR_FLOOR} eligible administrator accounts before activation`],
  };
}
