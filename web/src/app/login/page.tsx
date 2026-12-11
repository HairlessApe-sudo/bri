import { authNotice, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { redirect } from 'next/navigation';
import { WORKSPACE_HOME } from '@/lib/routes.mjs';
import Link from 'next/link';
import { AuthFrame, AuthUnavailable } from '@/components/auth-frame';
import { LoginForm } from '@/components/auth-forms';
import { createSupabaseServerClient, supabaseEnvironmentReady } from '@/lib/supabase/server';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ reason?: string }> }) {
  const { reason } = await searchParams;
  const enabled = process.env.BRI_UI_AUTH_MODE === 'supabase' && supabaseEnvironmentReady();
  const notice = authNotice(reason);
  // Someone who already holds a verified MFA session (e.g. arriving from the homepage's
  // Sign in) goes straight back to the workspace. Only the plain sign-in page does this:
  // any ?reason= means the workspace itself sent the visitor here, so no loop is possible.
  // The workspace still performs its full admission and authorization checks.
  if (enabled && !reason && await alreadyAdmitted()) redirect(WORKSPACE_HOME);

  return <AuthFrame eyebrow="SECURE ACCESS" title="Sign in to BRI" description="Use your provisioned account. A verified TOTP authenticator is required before workspace access.">
    {enabled ? <LoginForm notice={notice} /> : <AuthUnavailable message={process.env.BRI_UI_AUTH_MODE === 'synthetic' ? 'Hosted sign-in is disabled in the isolated synthetic development mode.' : 'Required Supabase authentication configuration is unavailable.'}>{process.env.BRI_UI_AUTH_MODE === 'synthetic' && <Link href="/workspace">Open the local synthetic workspace</Link>}</AuthUnavailable>}
    {reason === 'account-ineligible' && lifecycleEnabled() && <p className="auth-callout"><Link href="/auth/administrator-confirmation">Invited as a customer administrator? Confirm your administrator access →</Link></p>}
    <div className="login-preview"><span className="section-kicker">EXPLORE BRI</span><Link href="/preview">View the workspace interface <span>→</span></Link><p>Public UI-only preview. No account, no live data, and no authentication bypass.</p></div>
  </AuthFrame>;
}

async function alreadyAdmitted() {
  try {
    const client = await createSupabaseServerClient();
    const auth = await readWorkspaceAuth(client.auth);
    return 'destination' in auth && auth.destination === WORKSPACE_HOME;
  } catch {
    return false;
  }
}
