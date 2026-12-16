import { redirect } from 'next/navigation';
import { PageHeading } from '@/components/data-state';
import { KnowledgeLibrary } from '@/components/knowledge-library';
import { requireNavigationContext } from '@/lib/navigation-session';
import { featureEnabled } from '@/lib/workspace-features.mjs';
import '@/components/workspace-pages.css';

export const dynamic = 'force-dynamic';

export default async function Page() {
  const session = await requireNavigationContext('customer');
  if (session.mode !== 'supabase' || !featureEnabled('library')) redirect('/workspace');
  if (!(session.context.modules ?? []).includes('knowledge')) redirect('/workspace');
  return <>
    <PageHeading eyebrow="KNOWLEDGE LIBRARY" title="Knowledge library" description="Your organisation’s knowledge: written in BRI or taken from documents, reviewed, then published." />
    <KnowledgeLibrary />
  </>;
}
