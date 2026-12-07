import { PageHeading } from '@/components/data-state';
import { requireNavigationContext, readOwnAccountIdentity } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
  // Independent page guard; deduplicated only within this server request.
  await requireNavigationContext();
  const identity=await readOwnAccountIdentity();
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
