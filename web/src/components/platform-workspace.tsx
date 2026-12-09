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

export function PlatformWorkspace({ status }: { status: NoordlichtStatus }) {
  return <>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM / OVERVIEW</p>
      <h1>Platform Administration</h1><p className="lede">Current authorized development status. Platform authority does not grant customer knowledge access.</p>
    </div></header>
    <section className="content-panel" aria-labelledby="noordlicht-status">
      <div className="panel-toolbar"><h2 id="noordlicht-status">Noordlicht</h2><a className="text-link" href="/platform-administration/customers/noordlicht">Customer details →</a></div>
      <dl className="provenance-grid">
        <div><dt>Activation</dt><dd>{activationLabels[status.activation]}</dd></div>
        <div><dt>Administrator eligibility at this check</dt><dd>{eligibilityLabels[status.eligibility]}</dd></div>
      </dl>
      <p className="lede">Meeting the eligibility floor does not grant tenant permissions or approve an operation.</p>
      <p className="panel-copy">Noordlicht requires two eligible customer administrator accounts. Both accounts may belong to the same person; platform authority does not count towards this customer minimum.</p>
    </section>
    <section className="content-panel" aria-labelledby="platform-operations">
      <div className="panel-toolbar"><h2 id="platform-operations">Administrative capabilities</h2><a className="text-link" href="/platform-administration/customers">Customers →</a></div>
      <p className="lede">Initial platform bootstrap is complete and retired. Ordinary administration authenticates the acting administrator, not the target user.</p>
      <p className="lede">Customers shows live status, customer details and administrator eligibility, and supports initial administrator preparation where qualified. Platform user management, customer creation and activation are not enabled in this interface; they remain Owner-controlled setup operations until supported backend operations are qualified.</p>
    </section>
  </>;
}
