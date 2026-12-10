import '@/components/customer-administration.css';
import { notFound } from 'next/navigation';
import { ActivationPanel, CustomerSummary, EligibilityPanel } from '@/components/customer-administration-views';
import { AdministratorPreparationForm } from '@/components/customer-administration-forms';
import { ADMINISTRATOR_FLOOR, activationReadiness, contractEntry } from '@/lib/customer-administration.mjs';
import { readPlatformCustomers, requireNavigationContext } from '@/lib/navigation-session';
import { preparationEnabled } from '@/lib/customer-admin-client.mjs';
export const dynamic = 'force-dynamic';

export default async function CustomerDetailPage({ params }: { params: Promise<{ customerId: string }> }) {
  const { customerId } = await params;
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  const [customer] = await readPlatformCustomers(customerId);
  if (!customer) notFound();
  const readiness = activationReadiness(customer);
  return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS / {customer.name.toUpperCase()}</p>
      <h1>{customer.name}</h1><p className="lede">{customer.kind}. Status is read from BRI for your verified platform session; it does not grant access to customer records.</p></div></header>
    <section className="content-panel" aria-labelledby="customer-summary-title">
      <div className="panel-toolbar"><div><p className="section-kicker">CUSTOMER DETAILS</p><h2 id="customer-summary-title">Overview</h2></div></div>
      <CustomerSummary customer={customer} />
    </section>
    <EligibilityPanel customer={customer} floor={ADMINISTRATOR_FLOOR} />
    {customer.activation !== 'activated' && <section className="content-panel" aria-labelledby="admin-prep-title">
      <div className="panel-toolbar"><div><p className="section-kicker">INITIAL ADMINISTRATORS</p><h2 id="admin-prep-title">Prepare initial administrators</h2></div></div>
      <AdministratorPreparationForm customer={{ id: customer.id, name: customer.name, tenantId: customer.tenantId }} enabled={preparationEnabled()} />
    </section>}
    <ActivationPanel readiness={readiness} contract={contractEntry('customer-activation')} />
  </>;
}
