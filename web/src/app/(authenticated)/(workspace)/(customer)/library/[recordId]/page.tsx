import { notFound, redirect } from 'next/navigation';
import { PageHeading } from '@/components/data-state';
import { KnowledgeRecord } from '@/components/knowledge-library';
import { requireNavigationContext } from '@/lib/navigation-session';
import { featureEnabled } from '@/lib/workspace-features.mjs';
import '@/components/workspace-pages.css';

export const dynamic = 'force-dynamic';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export default async function Page({ params, searchParams }: { params: Promise<{ recordId: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const session = await requireNavigationContext('customer');
  if (session.mode !== 'supabase' || !featureEnabled('library') || !(session.context.modules ?? []).includes('knowledge')) redirect('/workspace');
  const { recordId } = await params;
  if (!UUID.test(recordId)) notFound();
  const saved = (await searchParams).saved === '1';
  return <>
    <PageHeading eyebrow="KNOWLEDGE LIBRARY" title="Knowledge" description="Content, status, provenance and history of one knowledge record." />
    <KnowledgeRecord recordId={recordId} saved={saved} />
  </>;
}
