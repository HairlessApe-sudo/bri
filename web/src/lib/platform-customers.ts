import 'server-only';
import { customerDirectory, findCustomer } from './customer-administration.mjs';
import { edgeHeaders } from './backend-proxy.mjs';

export const directoryEnabled = () => process.env.BRI_UI_CUSTOMER_DIRECTORY === 'qualified';
type Context = Parameters<typeof customerDirectory>[0];
type Customer = ReturnType<typeof customerDirectory>[number] & { eligibleCount?: number; requiredCount?: number; sector?: string; createdAt?: string };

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
  return rows.map(({tenant_id,display_name,activated,eligible_administrators,required_administrators,sector,created_at}) => {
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
      ...(optionalTimestamp(created_at) ? { createdAt: optionalTimestamp(created_at) } : {}) };
  });
}
