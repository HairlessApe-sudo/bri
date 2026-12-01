import Link from 'next/link';
import { Suspense } from 'react';
import { PageHeading } from '@/components/data-state';
import { WorkspaceNavigation } from '@/components/workspace-navigation';
import { DashboardDemo } from '@/components/demo-dashboard';
import { OrganisationDemo } from '@/components/demo-organisation';
import { AdministrationDemo, AccountDemo } from '@/components/demo-administration';
import { KnowledgeDemo } from '@/components/demo-knowledge';
import { IntelligenceDemo } from '@/components/demo-intelligence';
import './demo-workspace.css';

export const previewSections = ['dashboard', 'organization', 'knowledge', 'intelligence', 'administration', 'account'] as const;
export type PreviewSection = typeof previewSections[number];
const sections = {
  dashboard: { title: 'Dashboard', description: 'Organisation, knowledge and the evidence behind decisions — in one workspace.' },
  organization: { title: 'Organisation', description: 'Explore a fictional municipal structure, its responsibilities and associated knowledge.' },
  knowledge: { title: 'Knowledge', description: 'Find evidence, try a local submission and follow its independent review — without touching live data.' },
  intelligence: { title: 'Intelligence', description: 'Choose a profile, assemble evidence and explore an explicitly illustrative report.' },
  administration: { title: 'Administration', description: 'Explore fictional responsibilities and governance. Real access remains explicitly authorised.' },
  account: { title: 'Account', description: 'Understand the boundary between this fictional walkthrough and your protected account.' },
};

export function ProductPreview({ section = 'dashboard' }: { section?: PreviewSection }) {
  const content = sections[section];
  return <div className="app-frame preview-frame">
    <a className="skip-link" href="#preview-content">Skip to content</a>
    <aside className="sidebar">
      <Link href="/preview" className="brand" aria-label="BRI preview home"><span className="brand-mark">b</span><span><strong>BRI</strong><small>Knowledge infrastructure</small></span></Link>
      <div className="environment"><span className="preview-dot" />Fictional demonstration</div>
      <p className="nav-label">MUNICIPALITY OF NOORDLICHT</p><WorkspaceNavigation preview />
      <div className="sidebar-bottom"><span className="small-label">ISOLATED PRODUCT WALKTHROUGH</span><span className="instance-address">Fictional data · browser-local actions</span><span className="sidebar-footnote">No account is signed in. No protected data is requested. Preview actions grant no authority.</span><Link className="preview-signin" href="/login">Go to secure sign-in <span>→</span></Link></div>
    </aside>
    <main className="main-area" id="preview-content">
      <header className="topbar"><span className="breadcrumb">Noordlicht <span>/</span> {content.title}</span><div className="topbar-actions"><span className="preview-badge">Fictional preview</span><Link className="logout-button signin-link" href="/login">Sign in <span>↗</span></Link></div></header>
      <div className="page-content">
        <div className="preview-notice" role="note"><span className="notice-symbol">i</span><p><strong>Interactive fictional demonstration.</strong> No signed-in identity or live data. Workflow changes stay in this browser; no BRI or Supabase writes.</p></div>
        <PageHeading eyebrow={`WORKSPACE / ${content.title.toUpperCase()}`} title={content.title} description={content.description} />
        <Suspense fallback={<p className="state-message" role="status">Opening workspace…</p>}>
          {section === 'dashboard' && <DashboardDemo />}
          {section === 'organization' && <OrganisationDemo />}
          {section === 'knowledge' && <KnowledgeDemo />}
          {section === 'intelligence' && <IntelligenceDemo />}
          {section === 'administration' && <AdministrationDemo />}
          {section === 'account' && <AccountDemo />}
        </Suspense>
      </div>
      <footer className="page-footer"><span>BRI · Knowledge infrastructure</span><span>Isolated fictional preview · no live data</span></footer>
    </main>
  </div>;
}
