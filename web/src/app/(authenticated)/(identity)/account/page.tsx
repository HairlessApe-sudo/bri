import { PageHeading } from '@/components/data-state';
import { requireNavigationContext, readOwnAccountIdentity } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
  // Independent page guard; deduplicated only within this server request.
  await requireNavigationContext();
  const identity=await readOwnAccountIdentity();
  return <>
    <PageHeading eyebrow="MY ACCOUNT" title="My account" description="Your signed-in account. Account information is read-only." />
    <section className="content-panel">
      <p className="section-kicker">SIGNED-IN ACCOUNT</p>
      {identity ? <>
        <h2>Account information</h2>
        <dl>
          <dt>Email</dt><dd>{identity.email ?? 'Not provided'}</dd>
          <dt>Email confirmation</dt><dd>{identity.emailConfirmed ? 'Confirmed' : 'Not confirmed'}</dd>
          <dt>Sign-in security</dt><dd>Password and authenticator app</dd>
          <dt>Account reference</dt><dd className="mono breakable">{identity.id}</dd>
        </dl>
      </> : <><h2>Account information unavailable</h2><p>Your account information could not be loaded right now. Try again in a moment.</p></>}
      <p>What you can see and do in BRI is managed separately, by your organisation&rsquo;s administrators.</p>
      <p>Profile editing is not available here yet. If you lose access to your authenticator, contact Black Raven Studios support. Use Sign out at the top of the page to end this session.</p>
    </section>
  </>;
}
