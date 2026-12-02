import { redirect } from 'next/navigation';
import { AppShell } from '@/components/app-shell';
import { readWorkspaceAdmission, resolveUiAuthMode } from '@/lib/backend-proxy.mjs';
import { loginRoute, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { createSupabaseServerClient, supabaseEnvironmentReady } from '@/lib/supabase/server';

// Own-identity routes are distinct from customer content. Platform admission
// never mounts the customer route group or changes its authorization boundary.
export const dynamic = 'force-dynamic';

export default async function IdentityLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  let mode: string;
  try { mode = resolveUiAuthMode(process.env); }
  catch { redirect('/login?reason=auth-not-configured'); }
  if (mode === 'synthetic') return <AppShell authMode="synthetic">{children}</AppShell>;
  if (mode !== 'supabase' || !supabaseEnvironmentReady()) redirect('/login?reason=auth-not-configured');
  const auth = await (async () => {
    try { return await readWorkspaceAuth((await createSupabaseServerClient()).auth); }
    catch { return { reason: 'auth-unavailable' }; }
  })();
  if (auth.reason || !('accessToken' in auth) || !auth.accessToken) redirect(loginRoute(auth.reason));
  if (auth.destination !== '/') redirect(auth.destination ?? '/login?reason=auth-unavailable');
  const admission = await readWorkspaceAdmission(auth.accessToken);
  if (admission.workspace !== 'customer' && admission.workspace !== 'platform') redirect(loginRoute(admission.reason));
  return <AppShell authMode="supabase" workspace={admission.workspace}>{children}</AppShell>;
}
