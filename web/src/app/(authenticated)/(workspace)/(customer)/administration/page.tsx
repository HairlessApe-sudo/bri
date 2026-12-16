import { redirect } from 'next/navigation';
import { PageHeading } from '@/components/data-state';
import { OrganisationAdministration } from '@/components/organisation-administration';
import { requireNavigationContext } from '@/lib/navigation-session';
import { featureEnabled } from '@/lib/workspace-features.mjs';
import '@/components/workspace-pages.css';

export const dynamic = 'force-dynamic';

// Organisation administrators manage their own organisation: users, roles, structure, history. Every change is
// authorised again by the BRI API and the database (administrator status, fresh authenticator for changes).
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const session = await requireNavigationContext('customer');
  if (session.mode !== 'supabase' || !featureEnabled('administration')) redirect('/workspace');
  if (!session.context.authorization.customers[0]?.administrator) redirect('/workspace?reason=access-denied');
  const tab = (await searchParams).tab;
  return <>
    <PageHeading eyebrow="ADMINISTRATION" title="Administration" description="Manage your organisation’s users, roles and structure. Changes are recorded in the history." />
    <OrganisationAdministration structureEnabled={featureEnabled('structure')} initialTab={typeof tab === 'string' ? tab : 'users'} />
  </>;
}
