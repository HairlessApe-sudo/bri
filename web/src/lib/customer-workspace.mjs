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
    // Administrators manage the structure under Administration (administrative authority, no knowledge access).
    administrator: { feature: 'structure', source: '/api/workspace/customer-admin/structure', href: '/administration?tab=structure',
      summary: 'Departments, teams and how they relate. You manage them under Administration.' },
    summary: 'Departments, teams and how they relate.',
    empty: { title: 'Your structure has not been set up yet', next: 'Departments and teams will be set up here by your organisation\u2019s administrators.' },
    noPermission: 'Viewing the organisation structure has not been assigned to your account.' },
  { id: 'knowledge', title: 'Knowledge library', icon: 'library', href: '/knowledge', released: true, hiddenWithFeature: 'library',
    permission: 'knowledge:read', source: '/api/bri/v1/knowledge',
    summary: 'Approved organisational knowledge with its sources.',
    empty: { title: 'No approved knowledge yet', next: 'Approved knowledge will appear here once it has been added and approved.' },
    noPermission: 'Viewing the knowledge library has not been assigned to your account.' },
  { id: 'library', title: 'Knowledge library', icon: 'library', href: '/library', released: true, feature: 'library', module: 'knowledge',
    permission: null, anyPermissions: ['knowledge:read', 'knowledge:propose', 'knowledge:review', 'knowledge:publish'],
    source: '/api/workspace/library', count: (data) => Array.isArray(data?.records) ? data.records.length : null, metric: 'records',
    summary: 'Your organisation’s knowledge: create, review, publish and find it.',
    empty: { title: 'No knowledge yet', next: 'Add the first record or upload a document to start your library.' },
    noPermission: 'The knowledge library has not been assigned to your account.', administratorAssigns: true,
    administratorRequest: 'Being an administrator does not give access to knowledge. Request a role with knowledge access for yourself under Administration › Roles; another administrator approves it.' },
  { id: 'ai', title: 'BRI AI', icon: 'insight', href: '/ask', released: true, feature: 'ai', service: true, module: 'ai',
    permission: 'ai_question:ask', source: null,
    summary: 'Ask questions and get answers based on your organisation’s published knowledge.',
    empty: null, noPermission: 'Asking BRI AI has not been assigned to your account.', administratorAssigns: true,
    administratorRequest: 'Being an administrator does not give access to BRI AI. Request a role that includes asking BRI AI for yourself under Administration › Roles; another administrator approves it.',
    unavailable: 'BRI AI is enabled for your organisation but is not yet in service. Black Raven Studios will let you know when it can be used.' },
  { id: 'administration', title: 'Administration', icon: 'shield', href: '/administration', released: true, feature: 'administration',
    administratorOnly: true, permission: null, source: null,
    summary: 'Users, roles, organisation structure and the administrative history of your organisation.',
    empty: null, noPermission: '' },
  { id: 'decision-support', title: 'Decision support', icon: 'insight', href: '/intelligence', released: false,
    permission: 'ai_question:ask', source: null, summary: '', empty: null, noPermission: '' },
  { id: 'account', title: 'My account', icon: 'account', href: '/account', released: true,
    permission: null, source: null,
    summary: 'Your sign-in, security and authenticator.', empty: null, noPermission: '' },
]);

/**
 * Released modules only: unreleased modules never render, not even as disabled cards. `features` are the website
 * switches that are on; `administrator` shows administration to organisation administrators only.
 */
/** @param {readonly any[]} [modules] @param {{features?: string[], administrator?: boolean}} [options] */
export function visibleModules(modules = customerModules, { features = [], administrator = false } = {}) {
  const on = new Set(features);
  // A service module (BRI AI) stays visible while its service is off, once customer modules are managed, so its status shows.
  return modules.filter((module) => module.released === true && (!module.feature || on.has(module.feature) || (module.service && on.has('modules')))
    && !(module.hiddenWithFeature && on.has(module.hiddenWithFeature)) && (!module.administratorOnly || administrator));
}

/** null: no platform setting applies; true/false: whether BRS has enabled the module for this organisation. */
/** @param {any} module @param {string[]|null|undefined} modules @returns {boolean|null} */
export function customerEnabled(module, modules) {
  if (!module.module) return null;
  return Array.isArray(modules) ? modules.includes(module.module) : false;
}

export function permissionsFor(context) {
  return new Set(context?.authorization?.customers?.[0]?.permissions ?? []);
}

/**
 * How the signed-in person reaches a module: their own permissions, or (structure only) their administrative
 * authority. Administrative authority never reaches knowledge or BRI AI.
 */
/** @param {any} module @param {{administrator?: boolean, features?: string[], permissions?: Set<string>}} [options] */
export function moduleAccess(module, { administrator = false, features = [], permissions = new Set() } = {}) {
  const alt = module.administrator;
  // Their own permission comes first; administrative authority only where they lack it.
  if (administrator && alt && features.includes(alt.feature) && !(module.permission && permissions.has(module.permission))) {
    return { ...module, permission: null, anyPermissions: undefined, source: alt.source, href: alt.href, summary: alt.summary, viaAdministration: true };
  }
  return module;
}

/** Should the workspace request this module's data? Never without the permission. */
function permitted(module, permissions) {
  return (!module.permission || permissions.has(module.permission))
    && (!module.anyPermissions || module.anyPermissions.some((p) => permissions.has(p)));
}

/** @param {any} module @param {Set<string>} permissions @param {boolean|null} [enabled] */
export function shouldLoad(module, permissions, enabled = null) {
  return Boolean(module.source) && enabled !== false && permitted(module, permissions);
}

/**
 * @param {{permission: string|null, source: string|null, anyPermissions?: string[]}} module
 * @param {{permissions: Set<string>, customerEnabled?: boolean|null, serviceAvailable?: boolean, remote?: {loading?: boolean, error?: (Error & {status?: number})|null}|null, count?: number|null}} options
 * @returns {string}
 */
export function moduleState(module, { permissions, customerEnabled = null, remote = null, count = null, serviceAvailable = true }) {
  if (customerEnabled === false) return MODULE_STATES.NOT_ENABLED;
  if (!serviceAvailable) return MODULE_STATES.UNAVAILABLE;
  if (!permitted(module, permissions)) return MODULE_STATES.NO_PERMISSION;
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
      return 'This module is not part of your organisation’s BRI subscription yet. Contact Black Raven Studios to discuss enabling it.';
    case MODULE_STATES.NO_PERMISSION:
      return administrator
        ? (module.administratorRequest ?? `${module.noPermission} ${module.administratorAssigns ? 'Another administrator of your organisation can assign it to you under Administration.' : 'Assigning access to this module is not yet available to administrators. Contact Black Raven Studios support if you need it.'}`)
        : `${module.noPermission} Ask one of your organisation's administrators if you need it.`;
    case MODULE_STATES.UNAVAILABLE:
      return module.unavailable && !module.source ? module.unavailable : 'This information cannot be loaded right now. Try again in a moment.';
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
