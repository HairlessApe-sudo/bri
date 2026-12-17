import type { Metadata } from 'next';
import { AuthFrame } from '@/components/auth-frame';
import { AccountSetupForm } from '@/components/account-setup-form';
import { onboardingEnabled } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'Set up your account — BRI', referrer: 'no-referrer', robots: { index: false, follow: false } };

// For an administrator account prepared by BRI: from the single-use setup link in the onboarding email, or
// after signing in with a temporary password. Order: own password, authenticator app, administrator confirmation.
export default function AccountSetupPage() {
  return <AuthFrame eyebrow="ACCOUNT SETUP" title="Set up your BRI account"
    description="Black Raven Studios prepared an administrator account for your organisation in BRI. Choose your own password, set up an authenticator app and confirm your administrator access." backToSignIn>
    <AccountSetupForm enabled={onboardingEnabled()} />
  </AuthFrame>;
}
