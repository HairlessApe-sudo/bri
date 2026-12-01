import Link from 'next/link';
import { PageHeading } from '@/components/data-state';
import { WorkspaceNavigation } from '@/components/workspace-navigation';

export const previewSections = ['dashboard', 'organization', 'knowledge', 'intelligence', 'administration', 'account'] as const;
export type PreviewSection = typeof previewSections[number];
const sections = {
  dashboard: { title: 'Dashboard', description: 'One place for your organisation, its knowledge and the evidence behind it.', heading: 'Your workspace, in perspective.', detail: 'The live dashboard brings together authorised organisation structure and validated knowledge. No workspace information is loaded in this preview.', unavailable: 'Workspace overview unavailable', requirement: 'Sign in with a provisioned account to view information within your assigned scope.' },
  organization: { title: 'Organisation', description: 'Understand the structure and relationships that give knowledge its context.', heading: 'Structure before assumptions.', detail: 'The protected organisation view displays the nodes and relationships returned for your verified identity. This public view contains no organisation names, people or membership records.', unavailable: 'Organisation structure unavailable', requirement: 'A verified session and organisation permissions are required to load the structure.' },
  knowledge: { title: 'Knowledge', description: 'Explore validated records with their source references kept intact.', heading: 'Evidence stays connected.', detail: 'In the protected workspace, knowledge records connect to their source version, extraction, hash and location. Search and record content are not available in this preview.', unavailable: 'Knowledge records unavailable', requirement: 'Sign in to browse records authorised for your identity and scope.' },
  intelligence: { title: 'Intelligence', description: 'A dedicated place for evidence-led understanding.', heading: 'Insight requires evidence.', detail: 'Intelligence reports and analysis are not available in this release. No generated answers, recommendations or activity summaries are presented here.', unavailable: 'Intelligence is not available', requirement: 'Use the protected Knowledge workspace to inspect available records and source references.' },
  administration: { title: 'Administration', description: 'A clear boundary for workspace access and governance.', heading: 'Access is explicit.', detail: 'The protected user directory is separate from this visual preview. Account records, roles and administrative actions are never loaded here.', unavailable: 'Administration unavailable in preview', requirement: 'Sign in with an authorised account to open the protected user directory. Signing in alone does not grant administrator permissions.' },
  account: { title: 'Account', description: 'Your identity and access, without ambiguity.', heading: 'No account is signed in.', detail: 'This is a public interface preview, not a session. There is no profile, tenant selection or simulated identity. Account settings are not available in this release.', unavailable: 'Account information unavailable', requirement: 'Use secure sign-in to begin the real authentication flow. This preview does not create or alter an account.' },
};

export function ProductPreview({ section = 'dashboard' }: { section?: PreviewSection }) {
  const content = sections[section];
  return <div className="app-frame preview-frame">
    <a className="skip-link" href="#preview-content">Skip to content</a>
    <aside className="sidebar">
      <Link href="/preview" className="brand" aria-label="BRI preview home"><span className="brand-mark">b</span><span><strong>BRI</strong><small>Knowledge infrastructure</small></span></Link>
      <div className="environment"><span className="preview-dot" />UI-only preview</div>
      <p className="nav-label">EXPLORE THE WORKSPACE</p><WorkspaceNavigation preview />
      <div className="sidebar-bottom"><span className="small-label">PUBLIC VISUAL PREVIEW</span><span className="instance-address">No workspace connected</span><span className="sidebar-footnote">Navigation and layout only. No account is signed in. No protected data is requested.</span><Link className="preview-signin" href="/login">Go to secure sign-in <span>→</span></Link></div>
    </aside>
    <main className="main-area" id="preview-content">
      <header className="topbar"><span className="breadcrumb">BRI <span>/</span> {content.title}</span><div className="topbar-actions"><span className="preview-badge">UI-only preview</span><Link className="logout-button signin-link" href="/login">Sign in <span>↗</span></Link></div></header>
      <div className="page-content">
        <div className="preview-notice" role="note"><span className="notice-symbol">i</span><p><strong>A look inside, not a signed-in workspace.</strong> Public visual preview · no identity, no live data, no protected actions.</p></div>
        <PageHeading eyebrow={`WORKSPACE / ${content.title.toUpperCase()}`} title={content.title} description={content.description} />
        <section className="preview-hero"><div><p className="section-kicker">KNOWLEDGE INFRASTRUCTURE</p><h2>{content.heading}</h2><p>{content.detail}</p></div><div className="context-art" aria-hidden="true"><span /><span /><span /><i /><i /></div></section>
        <section className="content-panel unavailable-panel" aria-labelledby="unavailable-title"><div className="unavailable-icon" aria-hidden="true">↳</div><p className="section-kicker">{section === 'intelligence' ? 'NOT AVAILABLE IN THIS RELEASE' : 'NO DATA LOADED'}</p><h2 id="unavailable-title">{content.unavailable}</h2><p>{content.requirement}</p><Link className="solid-link" href="/login">Go to secure sign-in <span>→</span></Link><small>Preview navigation does not grant access.</small></section>
        {section === 'dashboard' && <section className="overview-grid preview-destinations" aria-label="Explore the interface"><article className="overview-panel"><p className="section-kicker">01 / CONTEXT</p><h3>Organisation</h3><p className="panel-copy">Explore the place for structure and relationships. Organisation data requires a verified session.</p><Link className="text-link" href="/preview/organization">View organisation layout →</Link></article><article className="overview-panel"><p className="section-kicker">02 / EVIDENCE</p><h3>Knowledge</h3><p className="panel-copy">Review the place for validated records and their provenance. No sample records are supplied.</p><Link className="text-link" href="/preview/knowledge">View knowledge layout →</Link></article></section>}
        <section className="principle-strip"><span className="principle-mark">↳</span><div><strong>Designed around trust.</strong><p>Real workspace access remains protected. This preview does not bypass authentication.</p></div></section>
      </div>
      <footer className="page-footer"><span>BRI · Knowledge infrastructure</span><span>Public UI-only preview · no live data</span></footer>
    </main>
  </div>;
}
