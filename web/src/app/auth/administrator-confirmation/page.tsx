import '@/components/customer-administration.css';
import { redirect } from 'next/navigation';
import { AuthFrame } from '@/components/auth-frame';
import { AdministratorConfirmation, AwaitingActivation } from '@/components/customer-administration-forms';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';
import { loginRoute, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { WORKSPACE_HOME } from '@/lib/routes.mjs';

export const dynamic = 'force-dynamic';

// For an invited customer administrator after their own password + TOTP sign-in.
// Only the provider session is required here; BRI access does not exist yet.
export default async function AdministratorConfirmationPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { status } = await searchParams;
  const supabase = await createSupabaseServerClient();
  const auth = await readWorkspaceAuth(supabase.auth);
  if (auth.reason) redirect(loginRoute(auth.reason));
  if (auth.destination !== WORKSPACE_HOME) redirect(auth.destination ?? '/login');
  return <AuthFrame eyebrow="ACCOUNT SETUP · STEP 3 OF 3" title="Confirm your administrator access"
    description="Black Raven Studios prepared this account as an administrator of your organisation in BRI. Your password and authenticator app are set up; confirm your administrator access to complete your onboarding. Confirmation is personal to this account and counts towards your organisation’s minimum of two administrators. Already confirmed? Confirming again keeps your eligibility current.">
    <ol className="setup-steps"><li>Choose your password</li><li>Set up your authenticator app</li><li><strong>Confirm your administrator access</strong></li></ol>
    {status === 'awaiting-activation' ? <AwaitingActivation /> : <AdministratorConfirmation enabled={lifecycleEnabled()} />}
    <p className="field-hint">If this account was not prepared as an administrator, confirmation is refused and nothing changes; contact BRI support.</p>
    <p><a href="/login">Back to sign in</a></p>
  </AuthFrame>;
}
