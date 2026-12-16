// Customer workspace presentation model (Release 3).
// Navigation and presentation only: every protected read is still authorised by the
// BRI API against the caller's current membership and grants. Nothing here grants access.

/**
 * Availability layers, from outermost to innermost:
 *  1. release   – is the module released to customer workspaces at all? (unreleased = hidden)
 *  2. customer  – has Black Raven Studios enabled the module for this organisation?
 *                 No platform-controlled capability record exists yet (see docs/release3-customer-workspace.md);
 *                 until it does, every released module counts as enabled. `null` = no record.
 *  3. permission – does the signed-in user hold the module's read permission?
 *  4. load      – loading, temporarily unavailable, denied at request time, empty or available.
 */
export const MODULE_STATES = Object.freeze({
  AVAILABLE: 'available',
  EMPTY: 'empty',
  NOT_ENABLED: 'not-enabled',
  NO_PERMISSION: 'no-permission',
  UNAVAILABLE: 'unavailable',
  LOADING: 'loading',
});

export const customerModules = Object.freeze([
  { id: 'organisation', title: 'Organisation structure', icon: 'structure', href: '/organization', released: true,
    permission: 'organisation:read', source: '/api/bri/v1/organizations/structure',
    summary: 'Departments, teams and how they relate.',
    empty: { title: 'Your structure has not been set up yet', next: 'Departments and teams will be set up here by your organisation\u2019s administrators.' },
    noPermission: 'Viewing the organisation structure has not been assigned to your account.' },
  { id: 'knowledge', title: 'Knowledge library', icon: 'library', href: '/knowledge', released: true,
    permission: 'knowledge:read', source: '/api/bri/v1/knowledge',
    summary: 'Approved organisational knowledge with its sources.',
    empty: { title: 'No approved knowledge yet', next: 'Approved knowledge will appear here once it has been added and approved.' },
    noPermission: 'Viewing the knowledge library has not been assigned to your account.' },
  { id: 'decision-support', title: 'Decision support', icon: 'insight', href: '/intelligence', released: false,
    permission: 'ai_question:ask', source: null, summary: '', empty: null, noPermission: '' },
  { id: 'account', title: 'My account', icon: 'account', href: '/account', released: true,
    permission: null, source: null,
    summary: 'Your sign-in, security and authenticator.', empty: null, noPermission: '' },
]);

/** Released modules only: unreleased modules never render, not even as disabled cards. */
export function visibleModules(modules = customerModules) {
  return modules.filter((module) => module.released === true);
}

export function permissionsFor(context) {
  return new Set(context?.authorization?.customers?.[0]?.permissions ?? []);
}

/** Should the workspace request this module's data? Never without the permission. */
export function shouldLoad(module, permissions, customerEnabled = null) {
  return Boolean(module.source) && customerEnabled !== false && (!module.permission || permissions.has(module.permission));
}

/**
 * @param {{permission: string|null, source: string|null}} module
 * @param {{permissions: Set<string>, customerEnabled?: boolean|null, remote?: {loading?: boolean, error?: (Error & {status?: number})|null}|null, count?: number|null}} options
 * @returns {string}
 */
export function moduleState(module, { permissions, customerEnabled = null, remote = null, count = null }) {
  if (customerEnabled === false) return MODULE_STATES.NOT_ENABLED;
  if (module.permission && !permissions.has(module.permission)) return MODULE_STATES.NO_PERMISSION;
  if (!module.source) return MODULE_STATES.AVAILABLE;
  if (!remote || remote.loading) return MODULE_STATES.LOADING;
  if (remote.error) {
    const status = remote.error.status;
    // A request-time denial is a genuine permission outcome, never retried or bypassed.
    if (status === 401 || status === 403 || status === 404) return MODULE_STATES.NO_PERMISSION;
    return MODULE_STATES.UNAVAILABLE;
  }
  return count === 0 ? MODULE_STATES.EMPTY : MODULE_STATES.AVAILABLE;
}

/** @type {Readonly<Record<string, {label: string, tone: string}>>} */
export const stateLabels = Object.freeze({
  [MODULE_STATES.AVAILABLE]: { label: 'Available', tone: 'positive' },
  [MODULE_STATES.EMPTY]: { label: 'Ready to set up', tone: 'neutral' },
  [MODULE_STATES.NOT_ENABLED]: { label: 'Not enabled', tone: 'neutral' },
  [MODULE_STATES.NO_PERMISSION]: { label: 'Not assigned', tone: 'neutral' },
  [MODULE_STATES.UNAVAILABLE]: { label: 'Temporarily unavailable', tone: 'warning' },
  [MODULE_STATES.LOADING]: { label: 'Checking…', tone: 'pending' },
});

/** Plain-language explanation for a module state, without internal authorisation detail. */
export function stateExplanation(module, state, { administrator = false } = {}) {
  switch (state) {
    case MODULE_STATES.NOT_ENABLED:
      return 'This module is not enabled for your organisation. Contact Black Raven Studios to discuss enabling it.';
    case MODULE_STATES.NO_PERMISSION:
      return administrator
        ? `${module.noPermission} Assigning access to this module is not yet available to administrators. Contact Black Raven Studios support if you need it.`
        : `${module.noPermission} Ask one of your organisation's administrators if you need it.`;
    case MODULE_STATES.UNAVAILABLE:
      return 'This information cannot be loaded right now. Try again in a moment.';
    case MODULE_STATES.EMPTY:
      return module.empty?.next ?? 'Nothing has been added yet.';
    default:
      return module.summary;
  }
}

/** Connection status shown to customers: no infrastructure or technology names. */
export const CONNECTION = Object.freeze({
  CONNECTED: { state: 'connected', tone: 'positive', label: 'Connected', detail: 'Your workspace is up to date.' },
  CONNECTING: { state: 'connecting', tone: 'warning', label: 'Connecting', detail: 'Establishing a secure connection…' },
  DEGRADED: { state: 'degraded', tone: 'warning', label: 'Temporarily unavailable', detail: 'Reconnecting automatically.' },
  ERROR: { state: 'error', tone: 'danger', label: 'Connection error', detail: 'BRI cannot be reached. If this persists, contact support.' },
});

export function connectionStatus({ loading, data, error, failures = 0 }) {
  if (loading && !data && !error) return CONNECTION.CONNECTING;
  if (data && data.status === 'ok' && !error) return CONNECTION.CONNECTED;
  const status = error?.status;
  const transient = !error || status === undefined || status === 502 || status === 503 || status === 504;
  return transient && failures < 3 ? CONNECTION.DEGRADED : CONNECTION.ERROR;
}
