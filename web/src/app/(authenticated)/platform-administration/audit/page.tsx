import '@/components/customer-administration.css';
import { StatusPill } from '@/components/customer-administration-views';
import { AUDIT_FILTERS, AUDIT_OUTCOMES, amsterdamDayStart, formatTimestamp, outcomeLabel } from '@/lib/customer-insight.mjs';
import { readAdministratorOptions, readPlatformAudit, readPlatformCustomers, requireNavigationContext } from '@/lib/navigation-session';
import { PLATFORM_AUDIT_TYPES, platformAuditEnabled } from '@/lib/platform-customers';
export const dynamic = 'force-dynamic';

const DATE = /^\d{4}-\d{2}-\d{2}$/;

// Platform Administration audit history: customer lifecycle, administrator and onboarding communication events
// across the customers the platform manages. Never credentials, tokens, setup links or message contents, and
// no customer-internal activity: the BRI API and database decide what is visible.
export default async function PlatformAuditPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const query = await searchParams;
  const one = (key: string) => (typeof query[key] === 'string' ? (query[key] as string).trim() : '');
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>The audit history requires native platform authorization.</p>;
  const heading = <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / AUDIT HISTORY</p>
    <h1>Audit history</h1><p className="lede">What happened to the customers BRI manages: creation, administrator preparation, onboarding emails, confirmation, activation, suspension and recovery. Each entry shows when, for which customer and administrator, and the outcome. Sign-ins, customer-internal activity, passwords, setup links and email contents are never shown.</p></div></header>;
  if (!platformAuditEnabled()) return <>{heading}<div className="integration-note" role="note"><p><strong>Not available yet.</strong> The audit history has not been switched on for BRI yet.</p></div></>;

  let customers: Awaited<ReturnType<typeof readPlatformCustomers>> = [];
  try { customers = await readPlatformCustomers(); } catch { customers = []; }
  const customer = customers.some(c => c.tenantId === one('customer')) ? one('customer') : '';
  const administrators = customer ? await readAdministratorOptions(customer) : [];
  const administrator = administrators.some(a => a.principalId === one('administrator')) ? one('administrator') : '';
  const type = (PLATFORM_AUDIT_TYPES as readonly string[]).includes(one('type')) ? one('type') : '';
  const outcome = ['success', 'failure', 'denied'].includes(one('outcome')) ? one('outcome') : '';
  const fromDate = DATE.test(one('from')) ? one('from') : '';
  const toDate = DATE.test(one('to')) ? one('to') : '';
  const from = amsterdamDayStart(fromDate) ?? undefined;
  const to = amsterdamDayStart(toDate, { nextDay: true }) ?? undefined;  // the end date is included
  const invalidPeriod = Boolean(from && to && from >= to);
  const filters = { customer, administrator, type, outcome, from: invalidPeriod ? undefined : from, to: invalidPeriod ? undefined : to };
  const paged = Boolean(one('before'));

  let page: Awaited<ReturnType<typeof readPlatformAudit>> = null;
  let unavailable = false;
  try { page = await readPlatformAudit({ ...filters, before: one('before'), beforeId: one('before_id') }); } catch { unavailable = true; }
  const kept = Object.fromEntries(Object.entries({ customer, administrator, type, outcome, from: fromDate, to: toDate }).filter(([, v]) => v));
  const filtered = Object.keys(kept).length > 0;
  const exportHref = `/api/platform/audit/export?${new URLSearchParams({ scope: 'filtered', ...kept })}`;
  const exportNotice = ({ 'too-many': 'There are more than 10,000 matching events. Choose a shorter period or narrower filters and export again.',
    'period-required': 'Choose both a start and an end date to export a period.', 'period-invalid': 'The start date is after the end date. Choose a valid period.',
    unavailable: 'The export could not be prepared just now. Nothing was exported; try again.' } as Record<string, string>)[one('export')] ?? null;
  const nextHref = page?.next ? `?${new URLSearchParams({ ...kept, before: page.next.before, before_id: page.next.beforeId })}` : null;

  return <>
    {heading}
    <section className="content-panel" aria-labelledby="audit-filter-title">
      <div className="panel-toolbar"><div><p className="section-kicker">FILTER</p><h2 id="audit-filter-title">Find events</h2></div></div>
      <form className="audit-filter audit-filter-grid" method="get" action="/platform-administration/audit">
        <label className="admin-field">Customer
          <select name="customer" defaultValue={customer}><option value="">All customers</option>
            {customers.map(c => <option key={c.tenantId} value={c.tenantId}>{c.name}</option>)}</select></label>
        <label className="admin-field">Administrator
          <select name="administrator" defaultValue={administrator} disabled={!customer}>
            <option value="">{customer ? 'All administrators' : 'Choose a customer first'}</option>
            {administrators.map(a => <option key={a.principalId} value={a.principalId}>{a.label}</option>)}</select></label>
        <label className="admin-field">Event
          <select name="type" defaultValue={type}>{AUDIT_FILTERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="admin-field">Outcome
          <select name="outcome" defaultValue={outcome}>{AUDIT_OUTCOMES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="admin-field">From<input type="date" name="from" defaultValue={fromDate} /></label>
        <label className="admin-field">To (inclusive)<input type="date" name="to" defaultValue={toDate} /></label>
        <div className="admin-form-actions">
          <button className="admin-button" type="submit">Apply filters</button>
          {filtered && <a className="text-link" href="/platform-administration/audit">Clear filters</a>}
        </div>
      </form>
      {invalidPeriod && <p className="field-error" role="alert">The start date is after the end date, so the period is ignored.</p>}
      <p className="field-hint">Dates are in Amsterdam time. Choose a customer to filter by one of its administrators.</p>
    </section>

    <section className="content-panel" aria-labelledby="audit-export-title">
      <div className="panel-toolbar"><div><p className="section-kicker">EXPORT</p><h2 id="audit-export-title">Export to CSV</h2></div>
        <a className="admin-button" href={exportHref} download data-export="filtered">Export CSV</a></div>
      <p className="field-hint">Export CSV downloads every event matching the filters above{filtered ? '' : ' (all events)'}, not only the page shown. Or export all events in a period:</p>
      <form className="audit-filter audit-export-period" method="get" action="/api/platform/audit/export">
        <input type="hidden" name="scope" value="range" />
        <label className="admin-field">From<input type="date" name="from" required defaultValue={fromDate} /></label>
        <label className="admin-field">To (inclusive)<input type="date" name="to" required defaultValue={toDate} /></label>
        <div className="admin-form-actions"><button className="admin-button secondary" type="submit" data-export="range">Export period</button></div>
      </form>
      {exportNotice && <p className="field-error" role="alert">{exportNotice}</p>}
      <p className="field-hint">Times are given in Amsterdam time and in UTC. Passwords, setup links and email contents are never included.</p>
    </section>

    <section className="content-panel" aria-labelledby="audit-list-title">
      <div className="panel-toolbar"><div><p className="section-kicker">EVENTS · NEWEST FIRST</p><h2 id="audit-list-title">Events</h2></div>
        {page && <span className="count-pill">{page.events.length}{page.next ? '+' : ''} shown</span>}</div>
      {unavailable || page === null
        ? <p className="state-message state-error" role="alert">The audit history could not be read from BRI just now. Nothing is shown rather than guessed; reload to try again.</p>
        : page.events.length === 0
          ? <p className="inline-empty" role="status">{filtered ? 'No events match these filters.' : 'No events recorded yet.'}</p>
          : <div className="table-wrap"><table className="audit-table">
            <thead><tr><th>When</th><th>Customer</th><th>Event</th><th>Administrator</th><th>By</th><th>Outcome</th></tr></thead>
            <tbody>{page.events.map(event => <tr key={event.id}>
              <td><time dateTime={event.at}>{formatTimestamp(event.at)}</time></td>
              <td><a className="text-link" href={`/platform-administration/customers/${encodeURIComponent(event.customer.tenantId)}`}>{event.customer.name}</a></td>
              <td>{event.label}</td>
              <td>{event.administrator ? <>{event.administrator.name ?? event.administrator.email ?? 'Administrator'}{event.administrator.name && event.administrator.email && <small className="cell-note">{event.administrator.email}</small>}</> : '—'}</td>
              <td>{event.actorRole === 'platform administrator' ? 'Platform administrator' : 'Customer administrator'}</td>
              <td><StatusPill tone={event.outcome === 'success' ? 'positive' : 'warning'}>{outcomeLabel(event.outcome, event.type)}</StatusPill></td>
            </tr>)}</tbody></table></div>}
      <div className="audit-pager">
        {paged && <a className="text-link" href={`?${new URLSearchParams(kept)}`}>Newest</a>}
        {nextHref && <a className="text-link" href={nextHref}>Older events →</a>}
      </div>
      <p className="field-hint">“Accepted by mail server” means the BRS mail server took the onboarding emails; delivery to the mailbox cannot be confirmed by BRI.</p>
    </section>
  </>;
}
