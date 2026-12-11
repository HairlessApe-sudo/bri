import '@/components/customer-administration.css';
import { redirect } from 'next/navigation';
import { AuthFrame } from '@/components/auth-frame';
import { AdministratorConfirmation } from '@/components/customer-administration-forms';
import { lifecycleEnabled } from '@/lib/customer-admin-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';
import { loginRoute, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { WORKSPACE_HOME } from '@/lib/routes.mjs';

export const dynamic = 'force-dynamic';

// For an invited customer administrator after their own password + TOTP sign-in.
// Only the provider session is required here; BRI access does not exist yet.
export default async function AdministratorConfirmationPage() {
  const supabase = await createSupabaseServerClient();
  const auth = await readWorkspaceAuth(supabase.auth);
  if (auth.reason) redirect(loginRoute(auth.reason));
  if (auth.destination !== WORKSPACE_HOME) redirect(auth.destination ?? '/login');
  return <AuthFrame eyebrow="CUSTOMER ADMINISTRATION" title="Confirm your administrator access"
    description="A BRI platform administrator prepared this account as a customer administrator. Confirm with your current verified sign-in. Confirmation is personal to this account and counts towards the customer’s two-administrator minimum until the account’s access, password, authenticator or recovery codes change. After such a change, confirm again here.">
    <AdministratorConfirmation enabled={lifecycleEnabled()} />
    <p className="field-hint">If this account was not prepared as an administrator, confirmation is refused and nothing changes.</p>
    <p><a href="/login">Back to sign in</a></p>
  </AuthFrame>;
}
