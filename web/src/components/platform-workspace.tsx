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
      <h1>Platform workspace</h1><p className="lede">Read-only status for Noordlicht. This workspace does not grant access to customer records or administration.</p>
    </div></header>
    <section className="content-panel" aria-labelledby="noordlicht-status">
      <div className="panel-toolbar"><h2 id="noordlicht-status">Noordlicht</h2></div>
      <dl className="provenance-grid">
        <div><dt>Activation</dt><dd>{activationLabels[status.activation]}</dd></div>
        <div><dt>Administrator eligibility at this check</dt><dd>{eligibilityLabels[status.eligibility]}</dd></div>
      </dl>
      <p className="lede">Meeting the eligibility floor does not grant tenant permissions or approve an operation.</p>
    </section>
    <section className="content-panel" aria-labelledby="platform-operations">
      <div className="panel-toolbar"><h2 id="platform-operations">Restricted CLI operations</h2></div>
      <p className="lede">First appointment, Noordlicht onboarding, and limited positive-observation refresh are CLI-only procedures under separate approvals (see the AM7 runbook). No commands run from this page.</p>
      <p className="lede">Administrator suspension or replacement and governed MFA reset are not available here. An observation refresh does not restore access after quorum loss.</p>
    </section>
  </>;
}
