import Link from 'next/link';

const activationLabels = { activated: 'Activated', 'not-activated': 'Not activated' };
const eligibilityLabels = {
  'meets-floor': 'At least two eligible administrators',
  'below-floor': 'Fewer than two eligible administrators',
  unavailable: 'Eligibility could not be confirmed',
};

type NoordlichtStatus = {
  activation: keyof typeof activationLabels;
  eligibility: keyof typeof eligibilityLabels;
};

export function PlatformWorkspace({ status, view = 'overview' }: { status: NoordlichtStatus; view?: 'overview' | 'customers' }) {
  return <>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM / OVERVIEW</p>
      <h1>Platform Administration</h1><p className="lede">Current authorized development status. Platform authority does not grant customer knowledge access.</p>
    </div></header>
    <nav aria-label="Platform Administration sections">
      <Link href="/platform-administration" aria-current={view === 'overview' ? 'page' : undefined}>Overview</Link>{' · '}
      <Link href="/platform-administration/customers" aria-current={view === 'customers' ? 'page' : undefined}>Customers</Link>
    </nav>
    {view === 'customers' && <section className="content-panel" aria-labelledby="noordlicht-status">
      <div className="panel-toolbar"><h2 id="noordlicht-status">Noordlicht</h2></div>
      <dl className="provenance-grid">
        <div><dt>Activation</dt><dd>{activationLabels[status.activation]}</dd></div>
        <div><dt>Administrator eligibility at this check</dt><dd>{eligibilityLabels[status.eligibility]}</dd></div>
      </dl>
      <p className="lede">Meeting the eligibility floor does not grant tenant permissions or approve an operation.</p>
      <p className="panel-copy">Noordlicht requires two eligible customer administrator accounts. Both accounts may belong to the same person; platform authority does not count towards this customer minimum.</p>
    </section>}
    {view === 'overview' && <section className="content-panel" aria-labelledby="platform-operations">
      <div className="panel-toolbar"><h2 id="platform-operations">Administrative capabilities</h2></div>
      <p className="lede">Initial platform bootstrap is complete and retired. Ordinary administration authenticates the acting administrator, not the target user.</p>
      <p className="lede">This checkpoint supplies the workspace shell and current protected status. Platform user management, customer creation and activation are not enabled here yet. Unsupported operations are not presented as working controls.</p>
    </section>}
  </>;
}
