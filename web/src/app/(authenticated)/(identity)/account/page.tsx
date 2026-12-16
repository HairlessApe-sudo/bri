import { PageHeading } from '@/components/data-state';
import { AccountSettings } from '@/components/account-settings';
import { requireNavigationContext, readOwnAccountIdentity } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
  // Independent page guard; deduplicated only within this server request.
  await requireNavigationContext();
  const identity=await readOwnAccountIdentity();
  return <>
    <PageHeading eyebrow="MY ACCOUNT" title="My account" description="Your personal details and sign-in security." />
    {identity ? <AccountSettings identity={identity} />
      : <section className="content-panel"><h2>Account information unavailable</h2><p>Your account information could not be loaded right now. Try again in a moment.</p></section>}
  </>;
}
