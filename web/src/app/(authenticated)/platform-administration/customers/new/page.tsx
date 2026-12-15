import '@/components/customer-administration.css';
import { CustomerOnboardingWizard } from '@/components/customer-onboarding-wizard';
import { requireNavigationContext } from '@/lib/navigation-session';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';
import { PLATFORM_FRESHNESS_SECONDS, onboardingEnabled } from '@/lib/customer-onboarding-client.mjs';
export const dynamic = 'force-dynamic';

export default async function NewCustomerPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customer administration requires native platform authorization.</p>;
  return <>
    <p className="back-link"><a href="/platform-administration/customers">← Customers</a></p>
    <header className="page-heading"><div><p className="eyebrow">PLATFORM ADMINISTRATION / CUSTOMERS / NEW</p>
      <h1>Create a customer</h1><p className="lede">Set up a new customer organisation in a few steps. BRI is organisation-independent: the type you choose is descriptive and imposes no structure.</p></div></header>
    <section className="content-panel"><CustomerOnboardingWizard enabled={lifecycleEnabled()} freshness={onboardingEnabled() ? PLATFORM_FRESHNESS_SECONDS : undefined} /></section>
  </>;
}
