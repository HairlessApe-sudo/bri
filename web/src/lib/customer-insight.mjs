// Pure helpers for the 0009 platform insight views (structure tree, audit list).

const TYPE_LABELS = { root: 'Organisation root', municipality: 'Organisation', department: 'Department', team: 'Team',
  functional_group: 'Functional group', division: 'Division', unit: 'Unit' };
export function nodeTypeLabel(type) {
  if (typeof type !== 'string' || !type) return 'Unit';
  return TYPE_LABELS[type] ?? type.replace(/[_-]+/g, ' ').replace(/^./, c => c.toUpperCase());
}

// Builds a forest from flat nodes. Cycles and missing parents never loop or disappear:
// a node whose parent is absent becomes a top-level entry marked detached.
export function buildTree(nodes) {
  const list = Array.isArray(nodes) ? nodes : [];
  const byId = new Map(list.map(node => [node.id, { ...node, children: [], detached: false }]));
  const roots = [];
  for (const node of byId.values()) {
    const parent = node.parentId ? byId.get(node.parentId) : null;
    if (parent && parent !== node) parent.children.push(node);
    else { node.detached = Boolean(node.parentId); roots.push(node); }
  }
  // Break cycles: anything not reachable from a top-level entry is surfaced as detached.
  const seen = new Set();
  const walk = (node, depth) => { if (seen.has(node.id) || depth > 64) return; seen.add(node.id); node.children.sort(byName); node.children.forEach(child => walk(child, depth + 1)); };
  roots.sort((a, b) => Number(a.detached) - Number(b.detached) || byName(a, b)).forEach(root => walk(root, 0));
  for (const node of byId.values()) if (!seen.has(node.id)) { node.detached = true; node.children = []; roots.push(node); seen.add(node.id); }
  return roots;
}
const byName = (a, b) => a.name.localeCompare(b.name, 'nl') || a.id.localeCompare(b.id);

export function structureSummary(nodes) {
  const counts = new Map();
  for (const node of Array.isArray(nodes) ? nodes : []) counts.set(node.type, (counts.get(node.type) ?? 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([type, count]) => ({ type, label: nodeTypeLabel(type), count }));
}

export const AUDIT_FILTERS = Object.freeze([
  ['', 'All events'],
  ['platform.tenant.created', 'Customer created'],
  ['platform.client_admin.prepared', 'Administrator prepared'],
  ['tenant.client_admin.confirmed', 'Administrator confirmed'],
  ['platform.client.activated', 'Customer activated'],
  ['platform.client_admin.suspended', 'Suspended by platform'],
  ['tenant.client_admin.suspended', 'Suspended by customer'],
  ['platform.client_admin.recovery_prepared', 'Replacement prepared'],
  ['platform.client_admin.onboarding_issued', 'Setup link issued'],
  ['platform.client_admin.onboarding_sent', 'Onboarding instructions sent'],
  ['platform.customer.module_enabled', 'Module enabled'],
  ['platform.customer.module_disabled', 'Module disabled'],
  ['platform.customer.setup_mode_enabled', 'Organisation setup mode activated'],
  ['platform.customer.setup_mode_ended', 'Organisation setup mode ended'],
  ['platform.customer.suspended', 'Customer suspended'],
  ['platform.customer.reactivated', 'Customer reactivated'],
  ['platform.customer.provisioned', 'Environment provisioned through BRS'],
  ['platform.customer.linked', 'Customer linked to BRS'],
  ['platform.customer.entitlements_applied', 'Entitlements applied from BRS'],
  ['platform.customer.emergency_revision', 'Emergency change by the platform administrator'],
]);

export const AUDIT_OUTCOMES = Object.freeze([['', 'All outcomes'], ['success', 'Succeeded'], ['failure', 'Failed'], ['denied', 'Denied']]);
export function outcomeLabel(outcome, type) {
  if (type === 'platform.client_admin.onboarding_sent') return outcome === 'success' ? 'Accepted by mail server' : 'Sending failed';
  return outcome === 'success' ? 'Succeeded' : outcome === 'failure' ? 'Failed' : outcome === 'denied' ? 'Denied' : 'Unknown';
}

// A calendar date (YYYY-MM-DD) as the start of that day in Amsterdam, as an ISO instant; null when invalid.
export function amsterdamDayStart(date, { nextDay = false } = {}) {
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
  const [y, m, d] = date.split('-').map(Number);
  const base = Date.UTC(y, m - 1, d + (nextDay ? 1 : 0));
  if (Number.isNaN(base) || new Date(Date.UTC(y, m - 1, d)).getUTCDate() !== d) return null;
  for (const offset of [1, 2]) {
    const instant = new Date(base - offset * 3600_000);
    const hour = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', hourCycle: 'h23', timeZone: 'Europe/Amsterdam' }).format(instant);
    if (hour === '00') return instant.toISOString();
  }
  return null;
}

export function shortId(id) { return typeof id === 'string' && id.length >= 8 ? id.slice(0, 8) : '—'; }

export function formatTimestamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Amsterdam', timeZoneName: 'short' }).format(date);
}
