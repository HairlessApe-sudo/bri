import { redirect } from 'next/navigation';
import { AppShell } from '@/components/app-shell';
import { PlatformWorkspace } from '@/components/platform-workspace';
import { readWorkspaceAdmission, resolveUiAuthMode } from '@/lib/backend-proxy.mjs';
import { loginRoute, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { createSupabaseServerClient, supabaseEnvironmentReady } from '@/lib/supabase/server';

// Recheck the request's verified cookie and BRI session on a server layout render.
export const dynamic = 'force-dynamic';

export default async function WorkspaceLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  let mode: string;
  try {
    mode = resolveUiAuthMode(process.env);
  } catch {
    return redirect('/login?reason=auth-not-configured');
  }
  if (mode === 'synthetic') return <AppShell authMode="synthetic">{children}</AppShell>;
  if (mode !== 'supabase' || !supabaseEnvironmentReady()) redirect('/login?reason=auth-not-configured');

  const auth = await (async () => {
    try {
      return await readWorkspaceAuth((await createSupabaseServerClient()).auth);
    } catch {
      return { reason: 'auth-unavailable' };
    }
  })();
  if (auth.reason || !('accessToken' in auth) || !auth.accessToken) redirect(loginRoute(auth.reason));
  if (auth.destination !== '/') redirect(auth.destination ?? '/login?reason=auth-unavailable');

  const admission = await readWorkspaceAdmission(auth.accessToken);
  if (admission.workspace === 'platform') {
    // Do not mount customer routes or navigation, even on a direct deep link.
    return <AppShell authMode="supabase" workspace="platform"><PlatformWorkspace status={admission.noordlicht} /></AppShell>;
  }
  if (admission.workspace !== 'customer') redirect(loginRoute(admission.reason));
  return <AppShell authMode="supabase">{children}</AppShell>;
}
