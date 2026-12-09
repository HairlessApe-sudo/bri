import '@/components/customer-administration.css';
import { CustomerCreationForm } from '@/components/customer-administration-forms';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic = 'force-dynamic';

export default async function NewCustomerPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS / NEW</p>
      <h1>Prepare a new customer</h1><p className="lede">Validate customer details and prepare a review draft for the Owner-controlled onboarding procedure. Creating a customer requires a supported backend operation and Owner approval.</p></div></header>
    <section className="content-panel"><CustomerCreationForm /></section>
  </>;
}
