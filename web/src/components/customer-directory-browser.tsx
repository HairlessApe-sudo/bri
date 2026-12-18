'use client';

import { useEffect, useMemo, useState } from 'react';
import { call } from '@/lib/workspace-client';
import { CONTINUITY, STATUS_FILTERS, administratorSummary, continuityState, filterCustomers, formatDate, lifecycleLabel, lifecycleTone, organisationTypeLabel, type OnboardingCustomer } from '@/lib/customer-onboarding.mjs';

const pill = (tone: string) => `status-pill status-${tone}`;

// Search and filtering happen in the browser over rows the server already read
// for this session; no extra request and no additional data.
export function CustomerDirectoryBrowser({ customers, showCreated, suspension = false }: { customers: OnboardingCustomer[]; showCreated: boolean; suspension?: boolean }) {
  // Customer access (active or suspended), read once from BRI when suspension is switched on.
  const [access, setAccess] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!suspension) return;
    void call<{ customers: { tenant_id: string; status: string }[] }>('platform/customer-service')
      .then(r => { if (r.ok && r.data) setAccess(Object.fromEntries(r.data.customers.map(c => [c.tenant_id, c.status]))); });
  }, [suspension]);
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const shown = useMemo(() => filterCustomers(customers, { query, status }), [customers, query, status]);
  return <>
    <div className="directory-controls" role="search">
      <label className="directory-search"><span className="sr-only">Search customers</span>
        <input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search by name or identifier" maxLength={80} /></label>
      <label className="directory-filter"><span className="sr-only">Filter by status</span>
        <select value={status} onChange={event => setStatus(event.target.value)}>{STATUS_FILTERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <span className="count-pill" aria-live="polite">{shown.length} of {customers.length}</span>
    </div>
    {shown.length === 0
      ? <p className="inline-empty" role="status">No customers match this search or filter.</p>
      : <div className="table-wrap"><table className="customer-table">
        <thead><tr><th>Customer</th><th>Identifier</th><th>Lifecycle</th><th>Administrators</th>{showCreated && <th>Created</th>}<th><span className="sr-only">Open</span></th></tr></thead>
        <tbody>{shown.map(customer => {
          const continuity = CONTINUITY[continuityState(customer)];
          const href = `/platform-administration/customers/${encodeURIComponent(customer.id)}`;
          return <tr key={customer.id}>
            <td><a className="knowledge-title" href={href}>{customer.name}</a><small className="cell-note">{organisationTypeLabel(customer.sector) ?? customer.kind}</small></td>
            <td className="mono">{customer.tenantId}</td>
            <td><span className={pill(lifecycleTone(customer))}>{lifecycleLabel(customer)}</span>
              {access[customer.tenantId] === 'suspended' && <span className={pill('warning')} data-customer-suspended={customer.tenantId}>Suspended</span>}</td>
            <td><span className={pill(continuity.tone)}>{continuity.label}</span><small className="cell-note">{administratorSummary(customer)}</small></td>
            {showCreated && <td>{formatDate(customer.createdAt) ?? '—'}</td>}
            <td><a className="text-link" href={href}>Manage →</a></td>
          </tr>;
        })}</tbody>
      </table></div>}
  </>;
}
