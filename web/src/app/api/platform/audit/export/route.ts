import { NextResponse } from 'next/server';
import { amsterdamDayStart, outcomeLabel } from '@/lib/customer-insight.mjs';
import { EXPORT_LIMIT, auditCsv, exportFileName } from '@/lib/audit-export.mjs';
import { readNavigationSession, readPlatformAudit } from '@/lib/navigation-session';
import { PLATFORM_AUDIT_TYPES, platformAuditEnabled, type PlatformAuditEvent, type PlatformAuditFilters } from '@/lib/platform-customers';

export const dynamic = 'force-dynamic';

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const TENANT = /^tenant-[a-z0-9](?:[a-z0-9-]{1,50}[a-z0-9])$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function back(request: Request, reason: string, params: URLSearchParams) {
  const target = new URL('/platform-administration/audit', request.url);
  for (const key of ['customer', 'administrator', 'type', 'outcome', 'from', 'to']) { const v = params.get(key); if (v) target.searchParams.set(key, v); }
  target.searchParams.set('export', reason);
  return NextResponse.redirect(target, { status: 303, headers: { 'cache-control': 'no-store' } });
}

// CSV export of the platform audit history. The same server-side session and BRI API authorization as the
// audit page: platform administrators only, the API decides which events exist and what they contain.
export async function GET(request: Request) {
  const session = await readNavigationSession().catch(() => null);
  if (!session || session.mode !== 'supabase') return new NextResponse('Sign in required', { status: 401, headers: { 'cache-control': 'no-store' } });
  if (!session.context.authorization.platform_administrator) return new NextResponse('Not available', { status: 403, headers: { 'cache-control': 'no-store' } });
  if (!platformAuditEnabled()) return new NextResponse('Not available', { status: 404, headers: { 'cache-control': 'no-store' } });

  const params = new URL(request.url).searchParams;
  const one = (key: string) => (params.get(key) ?? '').trim();
  const scope = one('scope') === 'range' ? 'range' : 'filtered';
  const fromDate = DATE.test(one('from')) ? one('from') : '';
  const toDate = DATE.test(one('to')) ? one('to') : '';
  const from = amsterdamDayStart(fromDate) ?? undefined;
  const to = amsterdamDayStart(toDate, { nextDay: true }) ?? undefined;
  if (scope === 'range' && (!from || !to)) return back(request, 'period-required', params);
  if (from && to && from >= to) return back(request, 'period-invalid', params);

  const filters: PlatformAuditFilters = scope === 'range' ? { from, to } : {
    customer: TENANT.test(one('customer')) ? one('customer') : undefined,
    administrator: TENANT.test(one('customer')) && UUID.test(one('administrator')) ? one('administrator') : undefined,
    type: (PLATFORM_AUDIT_TYPES as readonly string[]).includes(one('type')) ? one('type') : undefined,
    outcome: ['success', 'failure', 'denied'].includes(one('outcome')) ? one('outcome') : undefined,
    from, to,
  };

  const events: PlatformAuditEvent[] = [];
  let cursor: { before: string; beforeId: string } | null = null;
  try {
    for (;;) {
      const page = await readPlatformAudit({ ...filters, ...(cursor ? { before: cursor.before, beforeId: cursor.beforeId } : {}) }, 100);
      if (!page) return new NextResponse('Not available', { status: 403, headers: { 'cache-control': 'no-store' } });
      events.push(...page.events);
      if (events.length > EXPORT_LIMIT) return back(request, 'too-many', params);
      if (!page.next) break;
      cursor = page.next;
    }
  } catch {
    return back(request, 'unavailable', params);
  }
  return new NextResponse(auditCsv(events, outcomeLabel), { status: 200, headers: {
    'content-type': 'text/csv; charset=utf-8',
    'content-disposition': `attachment; filename="${exportFileName(new Date(), scope)}"`,
    'cache-control': 'no-store', 'x-content-type-options': 'nosniff',
  } });
}
