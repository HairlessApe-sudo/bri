import { PageHeading } from '@/components/data-state';
import { resolveUiAuthMode } from '@/lib/backend-proxy.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

// Identity is request-local and remains behind the ordinary workspace gate.
export const dynamic = 'force-dynamic';

export default async function Page() {
  let identity: { id: string; email: string | null; emailConfirmed: boolean } | null = null;
  try {
    if (resolveUiAuthMode(process.env) === 'supabase') {
      const { data, error } = await (await createSupabaseServerClient()).auth.getUser();
      if (!error && data.user) {
        identity = {
          id: data.user.id,
          email: data.user.email ?? null,
          emailConfirmed: Boolean(data.user.email_confirmed_at),
        };
      }
    }
  } catch {
    // Never render provider diagnostics, cookie/session data or metadata.
  }
  return <>
    <PageHeading eyebrow="WORKSPACE / ACCOUNT" title="Account" description="Your signed-in identity. Account information is read-only." />
    <section className="content-panel">
      <p className="section-kicker">SIGNED-IN IDENTITY</p>
      {identity ? <>
        <h2>Account information</h2>
        <dl>
          <dt>Email</dt><dd>{identity.email ?? 'Not provided'}</dd>
          <dt>Email confirmation</dt><dd>{identity.emailConfirmed ? 'Confirmed' : 'Not confirmed'}</dd>
          <dt>Provider account ID</dt><dd>{identity.id}</dd>
          <dt>Identity provider</dt><dd>Supabase Auth</dd>
        </dl>
      </> : <><h2>Identity unavailable</h2><p>Verified provider account information could not be loaded. No sample identity is shown.</p></>}
      <p>This information does not confer workspace permissions. Access remains subject to native BRI authorization.</p>
      <p>Profile editing and account recovery are not available here. Use Sign out in the workspace header to end this session.</p>
    </section>
  </>;
}
