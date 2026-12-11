// Platform Administration — customer onboarding and continuity presentation.
//
// Pure functions over customer rows that the server read from BRI for a verified
// platform session. Nothing here performs, simulates or authorizes an operation;
// every state shown is derived from values the backend reported.

export const CONTINUITY = Object.freeze({
  onboarding: { label: 'Onboarding', tone: 'pending',
    description: 'The customer is not yet activated. Administrators are prepared and each confirms their own access before activation.' },
  normal: { label: 'Normal', tone: 'positive',
    description: 'At least the required number of customer administrator accounts are eligible.' },
  degraded: { label: 'Degraded', tone: 'warning',
    description: 'Fewer eligible administrator accounts than required, but at least one. The customer keeps operating; restore the minimum.' },
  'recovery-required': { label: 'Recovery required', tone: 'danger',
    description: 'No eligible customer administrator account. Ordinary customer administration is unavailable until an administrator is restored.' },
  unknown: { label: 'Unknown', tone: 'neutral',
    description: 'Administrator eligibility could not be determined from the information available.' },
});

// Mirrors bri.api.customer_administration.governance_state (activated + counts).
export function continuityState(customer) {
  if (!customer) return 'unknown';
  if (customer.activation !== 'activated') return customer.activation === 'not-activated' ? 'onboarding' : 'unknown';
  if (Number.isSafeInteger(customer.eligibleCount) && Number.isSafeInteger(customer.requiredCount)) {
    return customer.eligibleCount >= customer.requiredCount ? 'normal' : customer.eligibleCount > 0 ? 'degraded' : 'recovery-required';
  }
  // Without counts (platform status context) only the floor is known.
  return customer.eligibility === 'meets-floor' ? 'normal' : 'unknown';
}

export function administratorSummary(customer) {
  if (Number.isSafeInteger(customer?.eligibleCount) && Number.isSafeInteger(customer?.requiredCount)) {
    return `${customer.eligibleCount} of ${customer.requiredCount} required eligible`;
  }
  return customer?.eligibility === 'meets-floor' ? 'Minimum met' : customer?.eligibility === 'below-floor' ? 'Below minimum' : 'Not reported';
}

export const LIFECYCLE = Object.freeze({
  activated: { label: 'Active', tone: 'positive' },
  'not-activated': { label: 'Onboarding', tone: 'pending' },
});
export function lifecycleLabel(customer) { return LIFECYCLE[customer?.activation]?.label ?? 'Unknown'; }
export function lifecycleTone(customer) { return LIFECYCLE[customer?.activation]?.tone ?? 'neutral'; }

// The four onboarding steps, each with a state the interface can show truthfully.
// flags: which operations are enabled in this environment.
export function onboardingSteps(customer, flags = {}) {
  const activated = customer?.activation === 'activated';
  const eligible = Number.isSafeInteger(customer?.eligibleCount) ? customer.eligibleCount : null;
  const required = Number.isSafeInteger(customer?.requiredCount) ? customer.requiredCount : 2;
  // Reported counts take precedence over the coarse eligibility label.
  const floorMet = activated || (eligible !== null ? eligible >= required : customer?.eligibility === 'meets-floor');
  const held = name => flags[name] ? null : 'Held in this environment until installation approval.';
  return [
    { id: 'organisation', title: 'Organisation details', state: 'done',
      detail: 'Customer and identifier recorded in BRI.' },
    { id: 'structure', title: 'Organisation root', state: 'done',
      detail: 'Created with the customer: exactly one organisational root.' },
    { id: 'administrators', title: 'Initial administrators', state: activated || floorMet ? 'done' : 'current',
      detail: activated || floorMet
        ? `Administrator minimum ${eligible !== null ? `met (${eligible} of ${required})` : 'met'}.`
        : `Prepare ${required} administrator accounts; each signs in with password and authenticator and confirms their own access.${Number.isSafeInteger(customer?.preparedCount) ? ` ${customer.preparedCount} prepared so far.` : ''}${eligible !== null ? ` ${eligible} of ${required} eligible now.` : ''}`,
      note: activated || floorMet ? null : held('preparation') },
    { id: 'activation', title: 'Readiness and activation', state: activated ? 'done' : floorMet ? 'current' : 'blocked',
      detail: activated ? 'Customer activated.' : floorMet ? 'Prerequisites reported met. Activation is a one-way, audited operation.' : 'Blocked until the administrator minimum is met.',
      note: activated ? null : held('lifecycle') },
  ];
}

// Overview counts. `complete` is false when the rows come from the limited
// platform status context rather than the customer directory.
export function platformIndicators(customers, { complete }) {
  const rows = Array.isArray(customers) ? customers : [];
  const states = rows.map(continuityState);
  return {
    complete: Boolean(complete),
    total: rows.length,
    active: rows.filter(row => row.activation === 'activated').length,
    onboarding: rows.filter(row => row.activation === 'not-activated').length,
    degraded: states.filter(state => state === 'degraded').length,
    recoveryRequired: states.filter(state => state === 'recovery-required').length,
  };
}

export const STATUS_FILTERS = Object.freeze([
  ['all', 'All customers'], ['active', 'Active'], ['onboarding', 'Onboarding'], ['attention', 'Needs attention'],
]);

export function filterCustomers(customers, { query = '', status = 'all' } = {}) {
  const needle = String(query).trim().toLowerCase();
  return (Array.isArray(customers) ? customers : []).filter(customer => {
    if (needle && !`${customer.name} ${customer.tenantId} ${customer.sector ?? ''}`.toLowerCase().includes(needle)) return false;
    if (status === 'active') return customer.activation === 'activated';
    if (status === 'onboarding') return customer.activation === 'not-activated';
    if (status === 'attention') return ['degraded', 'recovery-required', 'unknown'].includes(continuityState(customer));
    return true;
  });
}

// Organisation types offered at creation. Stored as the customer's sector; BRI
// itself is organisation-independent and attaches no behaviour to the value.
export const ORGANISATION_TYPES = Object.freeze([
  ['municipality', 'Municipality'],
  ['province', 'Province or regional authority'],
  ['water-authority', 'Water authority'],
  ['public-sector', 'Other public-sector organisation'],
  ['housing-association', 'Housing association'],
  ['healthcare', 'Healthcare organisation'],
  ['education', 'Education'],
  ['non-profit', 'Non-profit organisation'],
  ['commercial', 'Commercial organisation'],
  ['internal-development', 'Internal development'],
]);
const TYPE_LABEL = new Map(ORGANISATION_TYPES);
export function organisationTypeLabel(sector) {
  if (typeof sector !== 'string' || !sector) return null;
  return TYPE_LABEL.get(sector) ?? sector;
}

// Identifier suggestion from a display name: lowercase ASCII, single hyphens.
export function suggestIdentifier(name) {
  return String(name ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').replace(/-{2,}/g, '-').slice(0, 52).replace(/-+$/g, '');
}

export function formatDate(iso) {
  if (typeof iso !== 'string') return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Europe/Amsterdam' }).format(date);
}
