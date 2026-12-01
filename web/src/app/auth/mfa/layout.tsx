import { loginRoute, readVerifiedCookie } from '@/lib/auth-flow.mjs';
import { redirect } from 'next/navigation';
import { createSupabaseServerClient, supabaseEnvironmentReady } from '@/lib/supabase/server';

// Verify the current request's Auth cookies; do not prerender a build-time redirect.
export const dynamic = 'force-dynamic';

export default async function MfaLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  if (process.env.BRI_UI_AUTH_MODE !== 'supabase' || !supabaseEnvironmentReady()) redirect('/login?reason=auth-not-configured');

  const auth = await (async () => {
    try {
      return await readVerifiedCookie((await createSupabaseServerClient()).auth);
    } catch {
      return { reason: 'auth-unavailable' };
    }
  })();
  if (auth.reason) redirect(loginRoute(auth.reason));
  return children;
}
