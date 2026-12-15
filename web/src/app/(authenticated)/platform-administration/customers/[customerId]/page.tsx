import '@/components/customer-administration.css';
import { notFound } from 'next/navigation';
import { ActivationPanel, StatusPill } from '@/components/customer-administration-views';
import { ActivationControl, RecoveryAdministratorForm } from '@/components/customer-administration-forms';
import { AdministratorAccountsPanel, AdministratorProvisioningForm } from '@/components/customer-onboarding-forms';
import { PLATFORM_FRESHNESS_SECONDS, invitationsEnabled, onboardingEnabled } from '@/lib/customer-onboarding-client.mjs';
import { AwaitingContract, ContinuityPanel, OnboardingStepper, SectionNav } from '@/components/customer-management';
import { AuditPanel } from '@/components/customer-insight';
import { activationReadiness, contractEntry } from '@/lib/customer-administration.mjs';
import { continuityState, formatDate, lifecycleLabel, lifecycleTone, onboardingSteps, organisationTypeLabel } from '@/lib/customer-onboarding.mjs';
import { readCustomerAudit, readPlatformCustomers, requireNavigationContext } from '@/lib/navigation-session';
import { AUDIT_TYPES, insightEnabled } from '@/lib/platform-customers';
import { lifecycleEnabled, preparationEnabled } from '@/lib/customer-admin-client.mjs';
export const dynamic = 'force-dynamic';

export default async function CustomerDetailPage({ params, searchParams }: { params: Promise<{ customerId: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { customerId } = await params;
  const query = await searchParams;
  const one = (key: string) => (typeof query[key] === 'string' ? query[key] as string : '');
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  let rows: Awaited<ReturnType<typeof readPlatformCustomers>> | null = null;
  try { rows = await readPlatformCustomers(customerId); } catch { rows = null; }
  if (rows === null) return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <p className="state-message state-error" role="alert">This customer’s status could not be read from BRI just now. Nothing is shown rather than guessed; reload to try again.</p>
  </>;
  const [customer] = rows;
  if (!customer) notFound();
  const flags = { preparation: preparationEnabled(), lifecycle: lifecycleEnabled() };
  const readiness = activationReadiness(customer, { operationAvailable: flags.lifecycle });
  const activated = customer.activation === 'activated';
  const continuity = continuityState(customer);
  const created = formatDate(customer.createdAt);
  const insight = insightEnabled();
  // Only the supported platform lifecycle types; anything else from the URL means 'all events'.
  const auditType = (AUDIT_TYPES as readonly string[]).includes(one('type')) ? one('type') : '';
  const paged = Boolean(one('before'));
  let audit: Awaited<ReturnType<typeof readCustomerAudit>> = null;
  let auditUnavailable = false;
  if (insight) {
    audit = await readCustomerAudit(customer.tenantId, { type: auditType, before: one('before'), beforeId: one('before_id') })
      .catch(() => { auditUnavailable = true; return null; });
  }
  const onboarding = onboardingEnabled();
  const invitations = invitationsEnabled();
  return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS</p>
      <h1>{customer.name}</h1><p className="lede">Customer management. Status is read from BRI for your verified platform session; it does not grant access to this customer’s knowledge, financial information or operational intelligence.</p></div>
      <div className="page-actions"><StatusPill tone={lifecycleTone(customer) === 'positive' ? 'positive' : 'pending'}>{lifecycleLabel(customer)}</StatusPill></div></header>
    <SectionNav items={[['overview', 'Overview'], ...(activated ? [] : [['onboarding', 'Onboarding'] as [string, string]]), ['administrators', 'Administrators'], ['lifecycle', 'Lifecycle'], ['audit', 'Audit history']]} />

    <section className="content-panel" id="overview" aria-labelledby="overview-title">
      <div className="panel-toolbar"><div><p className="section-kicker">CUSTOMER</p><h2 id="overview-title">Overview</h2></div></div>
      <dl className="provenance-grid">
        <div><dt>Organisation</dt><dd>{customer.name}</dd></div>
        <div><dt>Identifier</dt><dd className="mono">{customer.tenantId}</dd></div>
        <div><dt>Organisation type</dt><dd>{organisationTypeLabel(customer.sector) ?? customer.kind}</dd></div>
        <div><dt>Created</dt><dd>{created ?? 'Not reported by the directory contract'}</dd></div>
        <div><dt>Lifecycle</dt><dd><StatusPill tone={activated ? 'positive' : 'pending'}>{lifecycleLabel(customer)}</StatusPill></dd></div>
        <div><dt>Source</dt><dd>{customer.source}</dd></div>
      </dl>
    </section>

    {!activated && <section className="content-panel" id="onboarding" aria-labelledby="onboarding-title">
      <div className="panel-toolbar"><div><p className="section-kicker">ONBOARDING</p><h2 id="onboarding-title">Onboarding status</h2></div></div>
      <OnboardingStepper steps={onboardingSteps(customer, flags)} />
    </section>}

    <ContinuityPanel customer={customer}>
      {onboarding && <div className="subsection">
        <h3>Administrator accounts</h3>
        <AdministratorAccountsPanel tenantId={customer.tenantId} invitations={invitations} enabled={onboarding} activated={activated} />
      </div>}
      {!activated && <div className="subsection">
        <h3>{(customer.preparedCount ?? 0) > 0 ? 'Add administrators' : 'Prepare administrators'}</h3>
        <AdministratorProvisioningForm customer={{ name: customer.name, tenantId: customer.tenantId }}
          existingCount={customer.preparedCount ?? 0} invitations={invitations} enabled={onboarding && flags.lifecycle} />
      </div>}
      {activated && (continuity === 'degraded' || continuity === 'recovery-required') && <div className="subsection">
        <RecoveryAdministratorForm customer={{ name: customer.name, tenantId: customer.tenantId }} enabled={flags.lifecycle} freshness={onboarding ? PLATFORM_FRESHNESS_SECONDS : undefined} />
      </div>}
      {activated && continuity === 'normal' && <p className="panel-copy">No action needed. Customer administrators manage their own administrator group inside the customer workspace, including suspension.</p>}
    </ContinuityPanel>

    <section id="lifecycle">
      {activated
        ? <section className="content-panel" aria-labelledby="lifecycle-title">
          <div className="panel-toolbar"><div><p className="section-kicker">LIFECYCLE</p><h2 id="lifecycle-title">Lifecycle and operational status</h2></div><StatusPill tone="positive">Active</StatusPill></div>
          <p className="panel-copy">Activation is one-way. The customer’s administrators can enter its workspace; knowledge access always requires explicit grants by the customer’s own administrators. Suspending or deactivating a customer is not an available operation.</p>
        </section>
        : <ActivationPanel readiness={readiness} contract={contractEntry('customer-activation')}
          control={<ActivationControl customer={{ name: customer.name, tenantId: customer.tenantId }} freshness={onboarding ? PLATFORM_FRESHNESS_SECONDS : undefined} />} />}
    </section>

    {insight ? <AuditPanel page={audit} tenant={customer.tenantId} type={auditType} unavailable={auditUnavailable} paged={paged} />
      : <AwaitingContract id="audit" kicker="AUDIT" title="Audit history">
        <p>Implemented and awaiting installation approval (0009 platform customer insight). Every customer operation is already recorded in BRI’s audit log; this view will list creation, administrator preparation, confirmation, activation, suspension and recovery with time, actor role and outcome — never credentials, tokens or request contents.</p>
      </AwaitingContract>}
  </>;
}
