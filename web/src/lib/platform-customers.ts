import 'server-only';
import { customerDirectory, findCustomer } from './customer-administration.mjs';
import { edgeHeaders } from './backend-proxy.mjs';

export const directoryEnabled = () => process.env.BRI_UI_CUSTOMER_DIRECTORY === 'qualified';
type Context = Parameters<typeof customerDirectory>[0];
type Customer = ReturnType<typeof customerDirectory>[number] & { eligibleCount?: number; requiredCount?: number; sector?: string; createdAt?: string; preparedCount?: number };

const optionalText = (value: unknown, max: number) =>
  typeof value === 'string' && value.length >= 1 && value.length <= max && !/[\p{Cc}\p{Cf}]/u.test(value) ? value : undefined;
const optionalTimestamp = (value: unknown) =>
  typeof value === 'string' && value.length <= 40 && !Number.isNaN(Date.parse(value)) ? new Date(value).toISOString() : undefined;

export async function platformCustomers(context: Context, token: string, id?: string): Promise<Customer[]> {
  if (!directoryEnabled()) {
    if (!id) return customerDirectory(context);
    const row = findCustomer(context, id);
    return row ? [row] : [];
  }
  if (process.env.BRI_UI_AUTH_MODE !== 'supabase' || !token) throw new Error('Customer directory unavailable');
  const base = new URL(process.env.BRI_API_ORIGIN ?? '');
  if (base.username || base.password || base.pathname !== '/' || base.search || base.hash ||
      (base.protocol !== 'https:' && !(process.env.NODE_ENV !== 'production' && base.protocol === 'http:' && ['localhost','127.0.0.1'].includes(base.hostname)))) throw new Error('Customer directory unavailable');
  const tenant = id === 'noordlicht' ? 'tenant-synth-noordlicht' : id;
  if (tenant && !/^tenant-[a-z0-9][a-z0-9-]{1,60}$/.test(tenant)) return [];
  const res = await fetch(new URL('/v1/platform/customers' + (tenant ? '/' + tenant : ''), base), {
    headers: { ...edgeHeaders(), authorization: `Bearer ${token}` }, redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(8000),
  });
  if (tenant && res.status === 404) return [];
  if (!res.ok) throw new Error('Customer directory unavailable');
  const body = await res.json();
  const rows = tenant ? [body] : body;
  if (!Array.isArray(rows) || rows.length > 100) throw new Error('Customer directory unavailable');
  return rows.map(({tenant_id,display_name,activated,eligible_administrators,required_administrators,sector,created_at,prepared_administrators}) => {
    if (typeof tenant_id !== 'string' || (tenant && tenant_id !== tenant) || typeof display_name !== 'string' ||
        typeof activated !== 'boolean' || !Number.isSafeInteger(eligible_administrators) || eligible_administrators < 0 ||
        !Number.isSafeInteger(required_administrators) || required_administrators < 2) throw new Error('Customer directory unavailable');
    const eligible = eligible_administrators >= required_administrators;
    return { id: tenant_id, tenantId: tenant_id, name: display_name, kind: 'Customer',
      activation: activated ? 'activated' : 'not-activated', eligibility: eligible ? 'meets-floor' : 'below-floor',
      activationLabel: activated ? 'Activated' : 'Not activated', eligibilityLabel: `${eligible_administrators} of ${required_administrators} required`, source: 'Live customer directory',
      eligibleCount: eligible_administrators, requiredCount: required_administrators,
      // Optional, forward-compatible fields: shown only when the directory contract returns them.
      ...(optionalText(sector, 60) ? { sector: optionalText(sector, 60) } : {}),
      ...(optionalTimestamp(created_at) ? { createdAt: optionalTimestamp(created_at) } : {}),
      ...(Number.isSafeInteger(prepared_administrators) && prepared_administrators >= 0 && prepared_administrators <= 1000 ? { preparedCount: prepared_administrators } : {}) };
  });
}

// ---- 0009 platform customer insight: organisation structure and lifecycle audit ----
export const insightEnabled = () => process.env.BRI_UI_PLATFORM_INSIGHT === 'qualified';
export class InsightUnavailable extends Error {}

function insightBase() {
  if (process.env.BRI_UI_AUTH_MODE !== 'supabase') throw new InsightUnavailable('Insight unavailable');
  const base = new URL(process.env.BRI_API_ORIGIN ?? '');
  if (base.username || base.password || base.pathname !== '/' || base.search || base.hash ||
      (base.protocol !== 'https:' && !(process.env.NODE_ENV !== 'production' && base.protocol === 'http:' && ['localhost','127.0.0.1'].includes(base.hostname)))) throw new InsightUnavailable('Insight unavailable');
  return base;
}
const TENANT = /^tenant-[a-z0-9](?:[a-z0-9-]{1,50}[a-z0-9])$/;
const NODE_TEXT = (value: unknown, max: number) => typeof value === 'string' && value.length >= 1 && value.length <= max && !/[\p{Cc}\p{Cf}]/u.test(value);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

async function insightGet(token: string, path: string) {
  if (!token) throw new InsightUnavailable('Insight unavailable');
  const res = await fetch(new URL(path, insightBase()), {
    headers: { ...edgeHeaders(), authorization: `Bearer ${token}` }, redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(8000),
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new InsightUnavailable('Insight unavailable');
  return res.json();
}

export type StructureNode = { id: string; type: string; name: string; parentId: string | null; createdAt: string };
export async function customerStructure(token: string, tenant: string): Promise<{ nodes: StructureNode[]; truncated: boolean } | null> {
  if (!TENANT.test(tenant)) return null;
  const body = await insightGet(token, `/v1/platform/customers/${tenant}/structure`);
  if (body === null) return null;
  if (!body || body.customer !== tenant || !Array.isArray(body.nodes) || body.nodes.length > 500 || typeof body.truncated !== 'boolean') throw new InsightUnavailable('Insight unavailable');
  const nodes = body.nodes.map((n: Record<string, unknown>) => {
    if (!NODE_TEXT(n.node_id, 200) || !NODE_TEXT(n.node_type, 60) || !NODE_TEXT(n.display_name, 200) ||
        !(n.parent_node_id === null || NODE_TEXT(n.parent_node_id, 200)) || !optionalTimestamp(n.created_at)) throw new InsightUnavailable('Insight unavailable');
    return { id: n.node_id as string, type: n.node_type as string, name: n.display_name as string, parentId: (n.parent_node_id as string | null), createdAt: optionalTimestamp(n.created_at)! };
  });
  return { nodes, truncated: body.truncated };
}

export const AUDIT_TYPES = ['platform.tenant.created', 'platform.client_admin.prepared', 'tenant.client_admin.confirmed', 'platform.client.activated',
  'platform.client_admin.suspended', 'tenant.client_admin.suspended', 'platform.client_admin.recovery_prepared'] as const;
export type AuditEvent = { id: string; at: string; type: string; label: string; outcome: string; actorRole: string; actorId: string; subjectId: string | null };
export type AuditPage = { events: AuditEvent[]; next: { before: string; beforeId: string } | null };
export async function customerAudit(token: string, tenant: string, options: { type?: string; before?: string; beforeId?: string; limit?: number } = {}): Promise<AuditPage | null> {
  if (!TENANT.test(tenant)) return null;
  const query = new URLSearchParams({ limit: String(options.limit ?? 25) });
  if (options.type && (AUDIT_TYPES as readonly string[]).includes(options.type)) query.set('type', options.type);
  if (options.before && options.beforeId && optionalTimestamp(options.before) && UUID.test(options.beforeId)) { query.set('before', options.before); query.set('before_id', options.beforeId); }
  const body = await insightGet(token, `/v1/platform/customers/${tenant}/audit?${query}`);
  if (body === null) return null;
  if (!body || body.customer !== tenant || !Array.isArray(body.events) || body.events.length > 100) throw new InsightUnavailable('Insight unavailable');
  const events = body.events.map((e: Record<string, unknown>) => {
    const actor = e.actor as Record<string, unknown> | undefined;
    if (typeof e.event_id !== 'string' || !UUID.test(e.event_id) || !optionalTimestamp(e.occurred_at) || !(AUDIT_TYPES as readonly string[]).includes(e.event_type as string) ||
        !NODE_TEXT(e.label, 80) || !['success', 'denied', 'failure'].includes(e.outcome as string) || !actor ||
        !['platform administrator', 'customer administrator'].includes(actor.role as string) || typeof actor.principal_id !== 'string' || !UUID.test(actor.principal_id) ||
        !(e.subject_principal_id === null || (typeof e.subject_principal_id === 'string' && UUID.test(e.subject_principal_id)))) throw new InsightUnavailable('Insight unavailable');
    return { id: e.event_id, at: optionalTimestamp(e.occurred_at)!, type: e.event_type as string, label: e.label as string, outcome: e.outcome as string,
      actorRole: actor.role as string, actorId: actor.principal_id, subjectId: e.subject_principal_id as string | null };
  });
  const next = body.next;
  if (next !== null && !(next && optionalTimestamp(next.before) && typeof next.before_id === 'string' && UUID.test(next.before_id))) throw new InsightUnavailable('Insight unavailable');
  return { events, next: next ? { before: next.before, beforeId: next.before_id } : null };
}
