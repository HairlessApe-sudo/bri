import '@/components/customer-administration.css';
import { IndicatorGrid } from '@/components/customer-management';
import { StatusPill } from '@/components/customer-administration-views';
import { lifecycleEnabled, preparationEnabled } from '@/lib/customer-admin-client.mjs';
import { CONTINUITY, continuityState, platformIndicators } from '@/lib/customer-onboarding.mjs';
import { readPlatformCustomers, requireNavigationContext } from '@/lib/navigation-session';
import { directoryEnabled } from '@/lib/platform-customers';
export const dynamic = 'force-dynamic';

export default async function Page() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Platform Administration requires native platform authorization.</p>;
  let customers: Awaited<ReturnType<typeof readPlatformCustomers>> | null = null;
  try { customers = await readPlatformCustomers(); } catch { customers = null; }
  const complete = directoryEnabled();
  const counts = customers ? platformIndicators(customers, { complete }) : null;
  const value = (n: number | undefined) => (counts && complete && n !== undefined ? n : '—');
  const gates: [string, boolean, string][] = [
    ['Customer directory', complete, 'Lists every customer with lifecycle and administrator status.'],
    ['Initial administrator preparation', preparationEnabled(), 'Prepares the two initial customer administrator accounts.'],
    ['Customer creation, activation and recovery', lifecycleEnabled(), 'Creates customers, activates them and restores lost administrators.'],
  ];
  return <>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM / OVERVIEW</p>
      <h1>Platform Administration</h1><p className="lede">Customer organisations on this BRI platform. Platform authority manages customers; it never grants access to their knowledge, financial information or operational intelligence.</p></div>
      <div className="page-actions"><a className="solid-link" href="/platform-administration/customers/new">Create customer →</a></div></header>

    <section className="content-panel" aria-labelledby="platform-indicators">
      <div className="panel-toolbar"><div><p className="section-kicker">{complete ? 'LIVE · CUSTOMER DIRECTORY' : 'CUSTOMER DIRECTORY NOT ENABLED'}</p><h2 id="platform-indicators">Customers</h2></div>
        <a className="text-link" href="/platform-administration/customers">All customers →</a></div>
      {customers === null
        ? <p className="state-message state-error" role="alert">Customer status could not be read from BRI just now. Nothing is shown rather than guessed; reload to try again.</p>
        : <IndicatorGrid items={[
          { label: 'Customer organisations', value: value(counts?.total) },
          { label: 'Active', value: value(counts?.active), tone: 'positive' },
          { label: 'Onboarding', value: value(counts?.onboarding), tone: 'pending' },
          { label: 'Administrator recovery required', value: value(counts?.recoveryRequired), tone: counts && complete && counts.recoveryRequired ? 'danger' : 'neutral', note: counts && complete && counts.degraded ? `${counts.degraded} degraded` : undefined },
        ]} />}
      {!complete && <p className="panel-copy">Totals appear once the customer directory is enabled for this environment. Until then BRI reports status for the demonstration customer only, shown below; no totals are inferred from it.</p>}
      {customers && !complete && customers.map(customer => <p className="panel-copy" key={customer.id}>
        <a className="text-link" href={`/platform-administration/customers/${encodeURIComponent(customer.id)}`}>{customer.name}</a>{' · '}
        {customer.activation === 'activated' ? 'Active' : 'Onboarding'} · administrators: {CONTINUITY[continuityState(customer)].label}</p>)}
    </section>

    <section className="content-panel" aria-labelledby="platform-health">
      <div className="panel-toolbar"><div><p className="section-kicker">PLATFORM SERVICE</p><h2 id="platform-health">Service health</h2></div></div>
      <dl className="provenance-grid">
        <div><dt>BRI API</dt><dd><StatusPill tone="positive">Responding</StatusPill><small className="cell-note">This page was authorized by the BRI API moments ago for your verified session.</small></dd></div>
        <div><dt>Customer status read</dt><dd>{customers === null ? <StatusPill tone="warning">Unavailable</StatusPill> : <StatusPill tone="positive">Available</StatusPill>}</dd></div>
      </dl>
    </section>

    <section className="content-panel" aria-labelledby="platform-capabilities">
      <div className="panel-toolbar"><div><p className="section-kicker">THIS ENVIRONMENT</p><h2 id="platform-capabilities">Customer management capabilities</h2></div></div>
      <div className="table-wrap"><table><thead><tr><th>Capability</th><th>Status</th><th>What it does</th></tr></thead>
        <tbody>{gates.map(([name, on, text]) => <tr key={name}><td>{name}</td>
          <td><StatusPill tone={on ? 'positive' : 'warning'}>{on ? 'Enabled' : 'Awaiting installation approval'}</StatusPill></td><td>{text}</td></tr>)}</tbody></table></div>
      <p className="panel-copy">Each capability is implemented end to end and enabled per environment only after its database installation has been qualified and approved.</p>
    </section>
  </>;
}
