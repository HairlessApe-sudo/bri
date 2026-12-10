import '@/components/customer-administration.css';
import { CustomerCreationForm } from '@/components/customer-administration-forms';
import { requireNavigationContext } from '@/lib/navigation-session';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';
export const dynamic = 'force-dynamic';

export default async function NewCustomerPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS / NEW</p>
      <h1>Create a customer</h1><p className="lede">Step 1 of the customer lifecycle: create the customer and its organisational root. Next you prepare two administrator accounts, each confirms their own access, and you activate the customer.</p></div></header>
    <section className="content-panel"><CustomerCreationForm enabled={lifecycleEnabled()} /></section>
  </>;
}
