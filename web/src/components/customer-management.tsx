// Server-rendered building blocks for Platform Administration customer management.
// They only present values the server read from BRI for a verified platform session.

import { StatusPill } from '@/components/customer-administration-views';
import { CONTINUITY, administratorSummary, continuityState, type OnboardingCustomer, type OnboardingStep, type Tone } from '@/lib/customer-onboarding.mjs';

const pillTone = (tone: Tone) => (tone === 'danger' ? 'warning' : tone) as 'positive' | 'warning' | 'neutral' | 'pending';

export function ContinuityPill({ customer }: { customer: OnboardingCustomer }) {
  const state = CONTINUITY[continuityState(customer)];
  return <span className={`status-pill status-${state.tone === 'danger' ? 'danger' : pillTone(state.tone)}`}>{state.label}</span>;
}

export function OnboardingStepper({ steps }: { steps: OnboardingStep[] }) {
  return <ol className="onboarding-stepper" aria-label="Onboarding steps">
    {steps.map((step, index) => <li key={step.id} className={`step-${step.state}`} aria-current={step.state === 'current' ? 'step' : undefined}>
      <span className="step-marker" aria-hidden="true">{step.state === 'done' ? '✓' : index + 1}</span>
      <div><strong>{step.title}</strong>
        <span className="step-state">{step.state === 'done' ? 'Complete' : step.state === 'current' ? 'Next step' : 'Blocked'}</span>
        <small>{step.detail}</small>{step.note && <small className="step-note">{step.note}</small>}</div>
    </li>)}
  </ol>;
}

export function ContinuityPanel({ customer, children }: { customer: OnboardingCustomer; children?: React.ReactNode }) {
  const key = continuityState(customer);
  const state = CONTINUITY[key];
  const counts = Number.isSafeInteger(customer.eligibleCount) && Number.isSafeInteger(customer.requiredCount);
  return <section className="content-panel" id="administrators" aria-labelledby="continuity-title">
    <div className="panel-toolbar"><div><p className="section-kicker">ADMINISTRATOR CONTINUITY</p><h2 id="continuity-title">Administrators</h2></div>
      <ContinuityPill customer={customer} /></div>
    <div className="continuity-grid">
      <div className={`continuity-state continuity-${key}`}><strong>{state.label}</strong><p>{state.description}</p></div>
      <dl className="continuity-facts">
        <div><dt>Eligible administrator accounts</dt><dd>{counts ? customer.eligibleCount : 'Not reported'}</dd></div>
        <div><dt>Required minimum</dt><dd>{counts ? customer.requiredCount : 2}</dd></div>
        <div><dt>Summary</dt><dd>{administratorSummary(customer)}</dd></div>
      </dl>
    </div>
    <ul className="continuity-rules">
      <li>An account becomes eligible after it signs in with password and authenticator and confirms its own administrator access. Changing its access, password, authenticator or recovery codes ends eligibility until it confirms again.</li>
      <li>Two eligible accounts may belong to the same person. Platform administrator authority never counts towards a customer’s minimum.</li>
      <li>Suspension and revocation are never blocked by the minimum; continuity is restored afterwards.</li>
      <li>Individual administrator names are not part of the platform directory contract; customer administrators see and manage them inside the customer workspace.</li>
    </ul>
    {children}
  </section>;
}

export function AwaitingContract({ id, title, kicker, children }: { id: string; title: string; kicker: string; children: React.ReactNode }) {
  return <section className="content-panel" id={id} aria-labelledby={`${id}-title`}>
    <div className="panel-toolbar"><div><p className="section-kicker">{kicker}</p><h2 id={`${id}-title`}>{title}</h2></div>
      <StatusPill tone="pending">Awaiting backend contract</StatusPill></div>
    <div className="integration-note" role="note">{children}</div>
  </section>;
}

export function SectionNav({ items }: { items: [string, string][] }) {
  return <nav className="section-nav" aria-label="Customer sections">{items.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</nav>;
}

export function IndicatorGrid({ items }: { items: { label: string; value: string | number; note?: string; tone?: Tone }[] }) {
  return <div className="indicator-grid">{items.map(item => <div key={item.label} className={`indicator indicator-${item.tone ?? 'neutral'}`}>
    <span>{item.label}</span><strong>{item.value}</strong>{item.note && <small>{item.note}</small>}</div>)}</div>;
}
