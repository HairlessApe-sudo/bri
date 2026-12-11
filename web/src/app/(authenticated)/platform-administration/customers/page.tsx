import '@/components/customer-administration.css';
import { IntegrationBoundaryTable } from '@/components/customer-administration-views';
import { CustomerDirectoryBrowser } from '@/components/customer-directory-browser';
import { customerAdministrationContract } from '@/lib/customer-administration.mjs';
import { readPlatformCustomers, requireNavigationContext } from '@/lib/navigation-session';
import { directoryEnabled } from '@/lib/platform-customers';
export const dynamic = 'force-dynamic';

export default async function CustomersPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  let customers: Awaited<ReturnType<typeof readPlatformCustomers>> | null = null;
  try { customers = await readPlatformCustomers(); } catch { customers = null; }
  const complete = directoryEnabled();
  return <>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS</p>
      <h1>Customers</h1><p className="lede">Customer organisations, their lifecycle and administrator continuity. Platform authority does not grant access to customer records.</p></div>
      <div className="page-actions"><a className="solid-link" href="/platform-administration/customers/new">Create customer →</a></div></header>
    <section className="content-panel" aria-labelledby="customer-list-title">
      <div className="panel-toolbar"><div><p className="section-kicker">{complete ? 'LIVE · READ FRESH ON EACH VISIT' : 'LIMITED · PLATFORM STATUS ONLY'}</p><h2 id="customer-list-title">Customer directory</h2></div></div>
      {customers === null
        ? <p className="state-message state-error" role="alert">The customer directory could not be read from BRI just now. No customers are shown rather than guessed; reload to try again.</p>
        : customers.length === 0
          ? <div className="empty-state" role="status"><strong>No customers yet.</strong><p>Create the first customer organisation to start onboarding.</p><a className="solid-link" href="/platform-administration/customers/new">Create customer →</a></div>
          : <CustomerDirectoryBrowser customers={customers} showCreated={customers.some(customer => customer.createdAt)} />}
      {!complete && <p className="panel-copy">The full customer directory is not enabled in this environment, so only the demonstration customer reported by the platform status contract is listed. No customers are inferred or invented.</p>}
    </section>
    <section className="content-panel" aria-labelledby="customer-integration-title">
      <div className="panel-toolbar"><div><p className="section-kicker">INTEGRATION BOUNDARY</p><h2 id="customer-integration-title">Customer administration capabilities</h2></div></div>
      <IntegrationBoundaryTable entries={[...customerAdministrationContract]} />
    </section>
  </>;
}
