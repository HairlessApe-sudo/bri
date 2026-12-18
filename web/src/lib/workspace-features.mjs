// Release 4 website switches and the exact BRI API routes the workspace forwarder may call.
// A switch is only set once the matching database package is installed (DB-6) and the API switch is qualified.

export function featureEnabled(name, env = process.env) {
  const keys = { modules: 'BRI_UI_CUSTOMER_MODULES', administration: 'BRI_UI_CUSTOMER_ADMINISTRATION',
    structure: 'BRI_UI_ORGANISATION_EDITOR', library: 'BRI_UI_KNOWLEDGE_LIBRARY', ai: 'BRI_UI_BRI_AI',
    suspension: 'BRI_UI_CUSTOMER_SUSPENSION' };
  return Object.hasOwn(keys, name) && env[keys[name]] === 'qualified';
}

const UUID = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
const TENANT = 'tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]';
const NODE = '[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}';
const ROLE = 'cr-[a-z0-9][a-z0-9-]{1,40}';

/** @typedef {{method: string, pattern: RegExp, feature: string, maxBody: number, query: string[]}} WorkspaceRoute */
// [method, path pattern, feature, maximum body bytes, allowed query keys]
/** @type {WorkspaceRoute[]} */
const ROUTES = /** @type {any[]} */ ([
  ['GET', `^/v1/platform/customers/${TENANT}/modules$`, 'modules', 0, []],
  ['PUT', `^/v1/platform/customers/${TENANT}/modules/(knowledge|ai)$`, 'modules', 200, []],
  ['GET', `^/v1/platform/customers/${TENANT}/setup-mode$`, 'administration', 0, []],
  ['GET', '^/v1/platform/customer-service$', 'suspension', 0, []],
  ['GET', `^/v1/platform/customers/${TENANT}/service$`, 'suspension', 0, []],
  ['PUT', `^/v1/platform/customers/${TENANT}/service$`, 'suspension', 700, []],
  ['PUT', `^/v1/platform/customers/${TENANT}/setup-mode$`, 'administration', 200, []],
  ['GET', '^/v1/customer-admin/setup$', 'administration', 0, []],
  ['POST', '^/v1/customer-admin/setup/end$', 'administration', 0, []],
  ['POST', '^/v1/customer-admin/batches$', 'administration', 400, []],
  ['POST', `^/v1/customer-admin/batches/${UUID}/(submit|withdraw)$`, 'administration', 0, []],
  ['POST', '^/v1/customer-admin/approvals/approve$', 'administration', 6000, []],
  ['GET', '^/v1/customer-admin/people$', 'administration', 0, []],
  ['GET', '^/v1/customer-admin/audit$', 'administration', 0, []],
  ['POST', '^/v1/customer-admin/roles$', 'administration', 4000, ['batch']],
  ['PUT', `^/v1/customer-admin/roles/${ROLE}$`, 'administration', 4000, ['batch']],
  ['DELETE', `^/v1/customer-admin/roles/${ROLE}$`, 'administration', 0, ['batch']],
  ['POST', '^/v1/customer-admin/assignments$', 'administration', 1000, ['batch']],
  ['POST', '^/v1/customer-admin/members$', 'administration', 2000, ['batch']],
  ['POST', `^/v1/customer-admin/members/${UUID}/suspension$`, 'administration', 0, []],
  ['POST', `^/v1/customer-admin/members/${UUID}/credentials$`, 'administration', 200, ['batch']],
  ['POST', `^/v1/customer-admin/administrators/${UUID}/suspension$`, 'administration', 0, []],
  ['POST', `^/v1/customer-admin/people/${UUID}/restore$`, 'administration', 200, ['batch']],
  ['POST', `^/v1/customer-admin/people/${UUID}/administrator$`, 'administration', 200, ['batch']],
  ['GET', '^/v1/customer-admin/approvals$', 'administration', 0, []],
  ['GET', '^/v1/customer-admin/approvals/summary$', 'administration', 0, []],
  ['POST', `^/v1/customer-admin/approvals/${UUID}/approve$`, 'administration', 0, []],
  ['POST', `^/v1/customer-admin/approvals/${UUID}/reject$`, 'administration', 1000, []],
  ['POST', `^/v1/customer-admin/approvals/${UUID}/withdraw$`, 'administration', 0, []],
  ['GET', '^/v1/customer-admin/structure$', 'structure', 0, []],
  ['POST', '^/v1/customer-admin/structure$', 'structure', 2000, ['batch']],
  ['PUT', `^/v1/customer-admin/structure/${NODE}$`, 'structure', 2000, ['batch']],
  ['DELETE', `^/v1/customer-admin/structure/${NODE}$`, 'structure', 0, ['batch']],
  ['GET', '^/v1/library$', 'library', 0, ['q', 'category', 'scope', 'status']],
  ['POST', '^/v1/library$', 'library', 260_000, []],
  ['POST', '^/v1/library/upload$', 'library', 7_200_000, []],
  ['GET', `^/v1/library/${UUID}$`, 'library', 0, []],
  ['PUT', `^/v1/library/${UUID}$`, 'library', 260_000, []],
  ['POST', `^/v1/library/${UUID}/(submit|approve|reject|publish|withdraw|archive|restore)$`, 'library', 2000, []],
  ['POST', '^/v1/intelligence/answers$', 'ai', 2000, []],
]).map(([method, pattern, feature, maxBody, query]) => ({ method, pattern: new RegExp(pattern), feature, maxBody, query }));

/** The allowed route for a request, or null. The path is the literal API path; nothing else is accepted. */
export function workspaceRoute(method, path, searchParams, env = process.env) {
  if (typeof path !== 'string' || path.includes('..') || path.includes('//') || /%|\\/.test(path)) return null;
  const route = ROUTES.find(r => r.method === method && r.pattern.test(path));
  if (!route || !featureEnabled(route.feature, env)) return null;
  for (const [key, value] of searchParams?.entries?.() ?? []) {
    if (!route.query.includes(key) || value.length > 200 || /[\u0000-\u001f]/.test(value)) return null;
  }
  return route;
}

/** The switches that are on, for navigation (server-side only: switches are not public configuration). */
export function enabledFeatures(env = process.env) {
  return ['modules', 'administration', 'structure', 'library', 'ai', 'suspension'].filter(name => featureEnabled(name, env));
}
