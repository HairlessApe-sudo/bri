import type { Metadata } from 'next';
import { AuthFrame } from '@/components/auth-frame';
import { AccountSetupForm } from '@/components/account-setup-form';
import { onboardingEnabled } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'Set up your account — BRI', referrer: 'no-referrer', robots: { index: false, follow: false } };

// For an administrator account prepared by BRI: after an invitation, or after signing in with a temporary
// password. Order: authenticator first (BRI requires it for every account), then the person's own password.
export default function AccountSetupPage() {
  return <AuthFrame eyebrow="ACCOUNT SETUP" title="Set up your account"
    description="Your organisation's administrator account was prepared in BRI. Secure it with an authenticator app and choose your own password; then confirm your administrator access.">
    <AccountSetupForm enabled={onboardingEnabled()} />
  </AuthFrame>;
}
