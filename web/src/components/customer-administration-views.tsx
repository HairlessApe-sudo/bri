// Server-rendered Platform Administration customer views. Props are computed
// from the verified platform context; these views never call an operation.
// Pages import customer-administration.css.

type Customer = {
  id: string; name: string; tenantId: string; kind: string;
  activation: string; eligibility: string; activationLabel: string; eligibilityLabel: string; source: string;
};
type Check = { id: string; label: string; state: 'met' | 'unmet' | 'unknown' | 'pending-integration'; detail: string };
type Readiness = { state: string; summary: string; checks: Check[] };
type ContractEntry = { id: string; capability: string; method: string; path: string; state: string; note?: string };

const checkLabels = { met: 'Met', unmet: 'Not met', unknown: 'Unknown', 'pending-integration': 'Awaiting integration' };

export function StatusPill({ tone, children }: { tone: 'positive' | 'warning' | 'neutral' | 'pending'; children: React.ReactNode }) {
  return <span className={`status-pill status-${tone}`}>{children}</span>;
}

export function activationTone(activation: string) { return activation === 'activated' ? 'positive' : 'neutral'; }
export function eligibilityTone(eligibility: string) { return eligibility === 'meets-floor' ? 'positive' : eligibility === 'below-floor' ? 'warning' : 'neutral'; }

export function CustomerDirectoryTable({ customers }: { customers: Customer[] }) {
  if (!customers.length) return <p className="inline-empty" role="status">No customer status is available from the platform status contract for this session.</p>;
  return <div className="table-wrap"><table className="customer-table">
    <thead><tr><th>Customer</th><th>Tenant</th><th>Activation</th><th>Administrator eligibility</th><th>Source</th><th><span className="sr-only">Open</span></th></tr></thead>
    <tbody>{customers.map(customer => <tr key={customer.id}>
      <td><a className="knowledge-title" href={`/platform-administration/customers/${encodeURIComponent(customer.id)}`}>{customer.name}</a><small className="cell-note">{customer.kind}</small></td>
      <td className="mono">{customer.tenantId}</td>
      <td><StatusPill tone={activationTone(customer.activation)}>{customer.activationLabel}</StatusPill></td>
      <td><StatusPill tone={eligibilityTone(customer.eligibility)}>{customer.eligibilityLabel}</StatusPill></td>
      <td>{customer.source}</td>
      <td><a className="text-link" href={`/platform-administration/customers/${encodeURIComponent(customer.id)}`}>Details →</a></td>
    </tr>)}</tbody>
  </table></div>;
}

export function CustomerSummary({ customer }: { customer: Customer }) {
  return <dl className="provenance-grid">
    <div><dt>Customer</dt><dd>{customer.name}</dd></div>
    <div><dt>Type</dt><dd>{customer.kind}</dd></div>
    <div><dt>Tenant identifier</dt><dd className="mono">{customer.tenantId}</dd></div>
    <div><dt>Activation</dt><dd><StatusPill tone={activationTone(customer.activation)}>{customer.activationLabel}</StatusPill></dd></div>
  </dl>;
}

export function EligibilityPanel({ customer, floor }: { customer: Customer; floor: number }) {
  return <section className="content-panel" aria-labelledby="eligibility-title">
    <div className="panel-toolbar"><div><p className="section-kicker">LIVE · PLATFORM STATUS CONTRACT</p><h2 id="eligibility-title">Administrator eligibility</h2></div>
      <StatusPill tone={eligibilityTone(customer.eligibility)}>{customer.eligibilityLabel}</StatusPill></div>
    <p className="panel-copy">{customer.name} requires at least {floor} eligible customer administrator accounts before activation. Both accounts may belong to the same person; platform authority does not count towards this minimum.</p>
    <p className="panel-copy">The status is read fresh for each page load. Meeting the floor does not grant tenant permissions or approve an operation. Individual account names are not exposed by this contract.</p>
  </section>;
}

export function ActivationPanel({ readiness, contract, control }: { readiness: Readiness; contract: ContractEntry; control?: React.ReactNode }) {
  const tone = readiness.state === 'activated' ? 'positive' : readiness.state === 'blocked' ? 'warning' : 'pending';
  const label = readiness.state === 'activated' ? 'Activated' : readiness.state === 'ready' ? 'Ready' : readiness.state === 'blocked' ? 'Blocked' : readiness.state === 'awaiting-integration' ? 'Held' : 'Unknown';
  return <section className="content-panel" aria-labelledby="activation-title">
    <div className="panel-toolbar"><div><p className="section-kicker">CUSTOMER ACTIVATION</p><h2 id="activation-title">Activation</h2></div><StatusPill tone={tone}>{label}</StatusPill></div>
    <p className="panel-copy" role="status">{readiness.summary}</p>
    <ol className="readiness-list">{readiness.checks.map(check => <li key={check.id} className={`readiness-${check.state}`}>
      <span className="readiness-state">{checkLabels[check.state]}</span><strong>{check.label}</strong><small>{check.detail}</small></li>)}</ol>
    {readiness.state === 'ready' && control}
    {readiness.state !== 'activated' && readiness.state !== 'ready' && <div className="integration-note">
      <p><strong>Activation control unavailable.</strong> {readiness.state === 'blocked' ? 'Two customer administrators must confirm their own access first.' : 'Activation is not enabled in this environment, so no control is presented that would appear to succeed.'}</p>
      <p className="mono">Integration boundary: {contract.method} {contract.path}</p>
    </div>}
  </section>;
}

export function IntegrationBoundaryTable({ entries }: { entries: ContractEntry[] }) {
  return <div className="table-wrap"><table>
    <thead><tr><th>Capability</th><th>Status</th><th>Backend contract</th></tr></thead>
    <tbody>{entries.map(entry => <tr key={entry.id}>
      <td>{entry.capability}</td>
      <td><StatusPill tone={entry.state === 'available' ? 'positive' : entry.state === 'implemented-held' ? 'warning' : 'pending'}>{entry.state === 'available' ? 'Available' : entry.state === 'implemented-held' ? 'Implemented · held' : 'Awaiting backend'}</StatusPill></td>
      <td><span className="mono">{entry.method} {entry.path}</span>{entry.note && <small className="cell-note">{entry.note}</small>}{entry.state === 'awaiting-backend' && <small className="cell-note">Proposed path; to be confirmed by the customer IAM implementation.</small>}</td>
    </tr>)}</tbody>
  </table></div>;
}
