import { KnowledgeWorkspace } from '@/components/knowledge-workspace';
import type { WorkflowView } from '@/components/product-workflows';
import { governedStartupEnabled } from '@/lib/governed-workflows.mjs';

export default async function KnowledgePage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const params = await searchParams;
  const view: WorkflowView = params.view === 'submit' || params.view === 'reviews' || params.view === 'classification' ? params.view : 'knowledge';
  const selection = { format: typeof params.format === 'string' ? params.format : undefined, job: typeof params.job === 'string' ? params.job : undefined };
  // URL-driven selection is navigation only, never tenant/principal authority.
  return <KnowledgeWorkspace key={`${view}:${selection.format}:${selection.job}`} apiBase="/api/bri/v1" view={view} workflowsEnabled={governedStartupEnabled} selection={selection} />;
}
