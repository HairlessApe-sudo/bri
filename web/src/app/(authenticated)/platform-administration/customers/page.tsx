import '@/components/customer-administration.css';
import { CustomerDirectoryTable, IntegrationBoundaryTable } from '@/components/customer-administration-views';
import { customerAdministrationContract, customerDirectory } from '@/lib/customer-administration.mjs';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic = 'force-dynamic';

export default async function CustomersPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  const customers = customerDirectory(session.context);
  return <>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS</p>
      <h1>Customers</h1><p className="lede">Customers whose status BRI reports to your verified platform session. Platform authority does not grant access to customer records.</p></div>
      <div className="page-actions"><a className="solid-link" href="/platform-administration/customers/new">Prepare new customer →</a></div></header>
    <section className="content-panel" aria-labelledby="customer-list-title">
      <div className="panel-toolbar"><div><p className="section-kicker">LIVE · READ FRESH ON EACH VISIT</p><h2 id="customer-list-title">Customer directory</h2></div><span className="count-pill">{customers.length} reported</span></div>
      <CustomerDirectoryTable customers={customers} />
      <p className="panel-copy">The current backend reports status for the Noordlicht demonstration customer only. A complete customer directory appears here once the customer IAM directory contract is integrated; no customers are inferred or invented.</p>
    </section>
    <section className="content-panel" aria-labelledby="customer-integration-title">
      <div className="panel-toolbar"><div><p className="section-kicker">INTEGRATION BOUNDARY</p><h2 id="customer-integration-title">Customer administration capabilities</h2></div></div>
      <IntegrationBoundaryTable entries={[...customerAdministrationContract]} />
    </section>
  </>;
}
