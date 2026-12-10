import { authNotice } from '@/lib/auth-flow.mjs';
import Link from 'next/link';
import { AuthFrame, AuthUnavailable } from '@/components/auth-frame';
import { LoginForm } from '@/components/auth-forms';
import { supabaseEnvironmentReady } from '@/lib/supabase/server';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ reason?: string }> }) {
  const { reason } = await searchParams;
  const enabled = process.env.BRI_UI_AUTH_MODE === 'supabase' && supabaseEnvironmentReady();
  const notice = authNotice(reason);

  return <AuthFrame eyebrow="SECURE ACCESS" title="Sign in to BRI" description="Use your provisioned account. A verified TOTP authenticator is required before workspace access.">
    {enabled ? <LoginForm notice={notice} /> : <AuthUnavailable message={process.env.BRI_UI_AUTH_MODE === 'synthetic' ? 'Hosted sign-in is disabled in the isolated synthetic development mode.' : 'Required Supabase authentication configuration is unavailable.'}>{process.env.BRI_UI_AUTH_MODE === 'synthetic' && <Link href="/">Open the local synthetic workspace</Link>}</AuthUnavailable>}
    {reason === 'account-ineligible' && lifecycleEnabled() && <p className="auth-callout"><Link href="/auth/administrator-confirmation">Invited as a customer administrator? Confirm your administrator access →</Link></p>}
    <div className="login-preview"><span className="section-kicker">EXPLORE BRI</span><Link href="/preview">View the workspace interface <span>→</span></Link><p>Public UI-only preview. No account, no live data, and no authentication bypass.</p></div>
  </AuthFrame>;
}
