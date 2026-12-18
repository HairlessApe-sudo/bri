'use client';

import Link from 'next/link';
import { useRemote } from '@/components/data-state';
import { ModuleIcon } from '@/components/workspace-icons';
import type { KnowledgeRecord, OrganizationStructure } from '@/lib/api';
import { MODULE_STATES, customerEnabled, moduleAccess, moduleState, shouldLoad, stateExplanation, stateLabels, visibleModules } from '@/lib/customer-workspace.mjs';

type Module = ReturnType<typeof visibleModules>[number] & { viaAdministration?: boolean; administratorRequest?: string };

export function CustomerWorkspace({ organisationName, administrator, permissions, features = [], enabledModules = null }: {
  organisationName: string | null; administrator: boolean; permissions: string[]; features?: string[]; enabledModules?: string[] | null;
}) {
  const granted = new Set(permissions);
  const modules: Module[] = visibleModules(undefined, { features, administrator }).map((module) => moduleAccess(module, { administrator, features, permissions: granted }));
  const serviceOn = (module: Module) => !(module as { service?: boolean }).service || features.includes(module.feature as string);
  // Platform module settings apply only once BRS manages them (the context then carries the enabled list).
  const enabledFor = (module: Module) => (enabledModules === null ? null : customerEnabled(module, enabledModules));
  const byId = Object.fromEntries(modules.map((module) => [module.id, module]));
  // Data is requested only for modules the account may read; denial is never provoked to render a card.
  const structure = useRemote<OrganizationStructure>(byId.organisation && shouldLoad(byId.organisation, granted) ? byId.organisation.source : null);
  const knowledge = useRemote<KnowledgeRecord[]>(byId.knowledge && shouldLoad(byId.knowledge, granted) ? byId.knowledge.source : null);
  const library = useRemote<{ records: unknown[] }>(byId.library && shouldLoad(byId.library, granted, enabledFor(byId.library)) ? byId.library.source : null);
  const facts: Record<string, { remote: { loading: boolean; error: Error | null } | null; count: number | null; metric: string }> = {
    organisation: { remote: structure, count: structure.data ? structure.data.nodes.filter((node) => node.parent_node_id).length : null, metric: byId.organisation?.viaAdministration ? 'departments and teams in your organisation' : 'departments and teams' },
    knowledge: { remote: knowledge, count: knowledge.data ? knowledge.data.length : null, metric: 'approved records' },
    library: { remote: library, count: library.data ? library.data.records.length : null, metric: 'records you can see' },
  };
  const name = organisationName ?? 'Your organisation';

  return <div className="customer-home">
    <section className="workspace-hero" aria-labelledby="workspace-title">
      <div className="workspace-hero-text">
        <p className="workspace-kicker">MY WORKSPACE</p>
        <h1 id="workspace-title">{name}</h1>
        <p>Your organisation&rsquo;s own BRI environment. Everything here is private to {organisationName ?? 'your organisation'} and visible only to the people it authorises.</p>
        <div className="workspace-badges">
          <span className="workspace-badge"><ModuleIcon name="shield" className="badge-icon" />{administrator ? 'Organisation administrator' : 'Member'}</span>
          <span className="workspace-badge subtle">Customer workspace</span>
        </div>
      </div>
    </section>

    <section aria-labelledby="modules-title">
      <div className="workspace-section-head"><h2 id="modules-title">Modules</h2><p>Modules appear here as they become available to your organisation.</p></div>
      <div className="module-grid">
        {modules.map((module) => <ModuleCard key={module.id} module={module} administrator={administrator}
          state={moduleState(module, { permissions: granted, customerEnabled: enabledFor(module), serviceAvailable: serviceOn(module), remote: facts[module.id]?.remote ?? null, count: facts[module.id]?.count ?? null })}
          count={facts[module.id]?.count ?? null} metric={facts[module.id]?.metric} />)}
      </div>
    </section>
  </div>;
}

function ModuleCard({ module, state, administrator, count, metric }: { module: Module; state: string; administrator: boolean; count: number | null; metric?: string }) {
  const { label, tone } = stateLabels[state];
  const open = state === MODULE_STATES.AVAILABLE || state === MODULE_STATES.EMPTY;
  const headingId = `module-${module.id}`;
  return <article className={`module-card state-${state}`} aria-labelledby={headingId} data-module={module.id} data-state={state}>
    <div className="module-card-top">
      <span className="module-icon-wrap"><ModuleIcon name={module.icon} /></span>
      <span className={`module-state tone-${tone}`}>{label}</span>
    </div>
    <h3 id={headingId}>{module.title}</h3>
    {state === MODULE_STATES.EMPTY && module.empty ? <p className="module-empty-title">{module.empty.title}</p> : null}
    <p className="module-copy">{stateExplanation(module, state, { administrator })}</p>
    {state === MODULE_STATES.AVAILABLE && count !== null && metric ? <p className="module-metric"><strong>{count.toLocaleString()}</strong> {metric}</p> : null}
    {open ? <Link className="module-action" href={module.href}>{module.viaAdministration ? 'Manage' : state === MODULE_STATES.EMPTY ? 'View' : 'Open'} <span aria-hidden="true">→</span><span className="sr-only"> {module.title}</span></Link> : null}
    {state === MODULE_STATES.NO_PERMISSION && administrator && module.administratorRequest
      ? <Link className="module-action" href="/administration?tab=roles" data-request-access={module.id}>Request access <span aria-hidden="true">→</span><span className="sr-only"> to {module.title}</span></Link> : null}
  </article>;
}
