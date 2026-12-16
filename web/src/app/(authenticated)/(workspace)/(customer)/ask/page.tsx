import { redirect } from 'next/navigation';
import { PageHeading } from '@/components/data-state';
import { BriAi } from '@/components/bri-ai';
import { requireNavigationContext } from '@/lib/navigation-session';
import { featureEnabled } from '@/lib/workspace-features.mjs';
import '@/components/workspace-pages.css';

export const dynamic = 'force-dynamic';

export default async function Page() {
  const session = await requireNavigationContext('customer');
  if (session.mode !== 'supabase' || !featureEnabled('ai') || !(session.context.modules ?? []).includes('ai')) redirect('/workspace');
  return <>
    <PageHeading eyebrow="BRI AI" title="Ask BRI" description="Answers from your organisation’s published knowledge, with the sources they come from." />
    <BriAi libraryEnabled={featureEnabled('library') && (session.context.modules ?? []).includes('knowledge')} />
  </>;
}
