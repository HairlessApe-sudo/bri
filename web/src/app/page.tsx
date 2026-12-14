import type { Metadata } from 'next';
import Link from 'next/link';
import { BriLogo, CompanyLink, CompanyWordmark, SupportLink } from '@/components/brand';
import { DemoRequestForm } from '@/components/demo-request-form';
import { BRS } from '@/lib/site.mjs';

// Public product website. Static content only: no session, tenant or customer data is
// read here, so the page can be served to anyone without exposing customer information.
export const dynamic = 'force-static';

export const metadata: Metadata = {
  title: 'BRI — Black Raven Intelligence | Organisational intelligence',
  description: 'BRI brings an organisation’s knowledge, structure and decisions together in one governed environment, with every answer traceable to its source.',
};

type Status = 'available' | 'planned';
const STATUS_LABEL: Record<Status, string> = { available: 'Available for demonstration', planned: 'Planned' };

const capabilities: { title: string; status: Status; text: string; points: string[] }[] = [
  {
    title: 'Knowledge Intelligence', status: 'available',
    text: 'Policies, procedures, decisions and reference documents become governed knowledge records, each linked to the source it came from.',
    points: ['Search across published knowledge', 'Answers cite the records they are based on', 'Source provenance with content fingerprints', 'Publication and review before knowledge is used'],
  },
  {
    title: 'Decision Support', status: 'available',
    text: 'For a question or case, BRI assembles an evidence brief from the knowledge a person is allowed to see — sources first, conclusions by people.',
    points: ['Evidence briefs built deterministically from cited records', 'Shows what is known, and what is missing', 'The final decision always stays with the authorised person'],
  },
  {
    title: 'Organisational structure', status: 'available',
    text: 'Departments, teams and responsibilities are modelled explicitly, so knowledge and access follow how the organisation actually works.',
    points: ['Organisation tree and relationships', 'Knowledge linked to owning units', 'Access granted per workspace and role'],
  },
  {
    title: 'Governance, security and traceability', status: 'available',
    text: 'Every customer has an isolated workspace. Access is explicit, administration is governed, and actions are recorded.',
    points: ['Mandatory two-factor authentication', 'Tenant isolation enforced in the database', 'Explicit membership, roles and knowledge access', 'Two-account administrator governance and audit trail'],
  },
];

const planned = [
  { title: 'AI-assisted analysis', text: 'Optional language-model assistance on top of the evidence brief, only after explicit approval per organisation and with the evidence still shown.' },
  { title: 'Source-system connectors', text: 'Importing from document management and case systems instead of curated uploads.' },
  { title: 'Self-service onboarding', text: 'Customer administrators setting up their own organisation structure and users within governed limits.' },
];

const problems = [
  ['Knowledge is scattered', 'What an organisation knows sits in documents, mailboxes, systems and people’s heads, and is hard to find when it is needed.'],
  ['Decisions are hard to trace', 'It is often unclear which policy, precedent or advice a decision relied on, and whether that source was current.'],
  ['Continuity depends on people', 'When experienced colleagues move on, their knowledge of how and why things are done leaves with them.'],
  ['Access must be right', 'Sensitive knowledge has to reach the people who are allowed to use it — and nobody else.'],
];

const benefits = [
  ['Faster, sourced answers', 'Colleagues find the relevant policy or precedent with the sources in view, instead of asking around.'],
  ['Consistent decisions', 'Comparable questions are answered from the same governed evidence.'],
  ['Accountability by design', 'Every answer and brief can be traced back to the records and versions it used.'],
  ['Knowledge that stays', 'Knowledge is captured as organisational records rather than personal know-how.'],
];

const useCases = [
  ['Policy questions', 'Which rules and earlier decisions apply to this situation, and where are they written down?'],
  ['Case preparation', 'Collecting the relevant precedents and procedures before a case is assessed.'],
  ['Onboarding colleagues', 'Giving new staff a governed route into how the organisation works.'],
  ['Preparing decisions', 'Putting the evidence for a proposal in one place, with its sources, for the person who decides.'],
];

export default function HomePage() {
  return <div className="site">
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header">
      <div className="site-container site-header-inner">
        <Link href="/" className="site-logo" aria-label="BRI home"><BriLogo className="site-logo-img" priority /></Link>
        <nav aria-label="Main" className="site-nav">
          <a href="#overview">Overview</a><a href="#capabilities">Capabilities</a><a href="#governance">Governance</a><a href="#use-cases">Use cases</a>
        </nav>
        <div className="site-actions">
          <SupportLink className="site-link" />
          <Link href="/login" className="btn btn-outline">Sign in</Link>
          <a href="#demo" className="btn btn-primary">Request a demo</a>
        </div>
      </div>
    </header>

    <main id="main">
      <section className="hero">
        <div className="site-container hero-inner">
          <div className="hero-copy">
            <p className="eyebrow">Black Raven Intelligence</p>
            <h1>Organisational intelligence you can trace back to its source.</h1>
            <p className="hero-lede">BRI brings an organisation’s knowledge, structure and decisions together in one governed environment. People find what the organisation knows, see the evidence behind it, and decide with that evidence in view.</p>
            <div className="hero-actions"><a href="#demo" className="btn btn-primary btn-lg">Request a demo</a><Link href="/login" className="btn btn-light btn-lg">Sign in</Link></div>
            <p className="hero-note">BRI is available for demonstrations and is being prepared for its first customer deployments. It is not yet generally available.</p>
          </div>
          <div className="hero-visual" aria-hidden="true"><BriLogo className="hero-logo" /></div>
        </div>
      </section>

      <section id="overview" className="site-section">
        <div className="site-container">
          <p className="eyebrow">What BRI is</p>
          <h2>One governed place for what your organisation knows.</h2>
          <p className="section-lede">BRI is an organisational intelligence platform. It turns curated organisational knowledge into governed records, connects them to the structure of the organisation, and supports decisions with evidence people can check. It is built to keep every customer’s information separate and every answer accountable.</p>
          <div className="card-grid four">{problems.map(([title, text]) => <article key={title} className="site-card"><h3>{title}</h3><p>{text}</p></article>)}</div>
        </div>
      </section>

      <section id="capabilities" className="site-section alt">
        <div className="site-container">
          <p className="eyebrow">Capabilities</p>
          <h2>What BRI does today — and what comes next.</h2>
          <p className="section-lede">Capabilities marked <em>Available for demonstration</em> work in the current platform and can be shown with synthetic data. Capabilities marked <em>Planned</em> are on the roadmap and are not part of the platform today.</p>
          <div className="card-grid two">{capabilities.map(item => <article key={item.title} className="site-card capability">
            <span className={`status-chip ${item.status}`}>{STATUS_LABEL[item.status]}</span>
            <h3>{item.title}</h3><p>{item.text}</p>
            <ul>{item.points.map(point => <li key={point}>{point}</li>)}</ul>
          </article>)}</div>
          <h3 className="subhead">Planned</h3>
          <div className="card-grid three">{planned.map(item => <article key={item.title} className="site-card planned">
            <span className="status-chip planned">{STATUS_LABEL.planned}</span><h3>{item.title}</h3><p>{item.text}</p>
          </article>)}</div>
        </div>
      </section>

      <section id="governance" className="site-section">
        <div className="site-container split">
          <div>
            <p className="eyebrow">Governance, security and traceability</p>
            <h2>Built so that access is explicit and every answer is accountable.</h2>
            <p className="section-lede">BRI treats governance as part of the product, not an add-on. Nobody sees a customer’s knowledge without an explicit, recorded grant, and nothing is presented as fact without its source.</p>
          </div>
          <dl className="fact-list">
            <div><dt>Isolated workspaces</dt><dd>Each organisation has its own workspace; isolation is enforced by the database itself, not only by the application.</dd></div>
            <div><dt>Strong sign-in</dt><dd>Every user signs in with a password and a mandatory authenticator code.</dd></div>
            <div><dt>Explicit access</dt><dd>Membership, roles and access to knowledge are granted explicitly and can be withdrawn.</dd></div>
            <div><dt>Governed administration</dt><dd>Sensitive administrative changes require approval from a second administrator account. Who controls each account is the customer’s decision.</dd></div>
            <div><dt>Traceable evidence</dt><dd>Records keep their source and a content fingerprint; answers and briefs cite them.</dd></div>
            <div><dt>Human decisions</dt><dd>BRI supports decisions. The final decision always remains with the authorised person.</dd></div>
          </dl>
        </div>
      </section>

      <section className="site-section alt">
        <div className="site-container">
          <p className="eyebrow">Benefits</p>
          <h2>What organisations gain.</h2>
          <div className="card-grid four">{benefits.map(([title, text]) => <article key={title} className="site-card"><h3>{title}</h3><p>{text}</p></article>)}</div>
        </div>
      </section>

      <section id="use-cases" className="site-section">
        <div className="site-container">
          <p className="eyebrow">Use cases</p>
          <h2>Starting with municipalities — not limited to them.</h2>
          <p className="section-lede">Municipalities are the first sector BRI is being prepared for: they work with large bodies of policy, regulation and precedent, and are accountable for every decision. The platform itself is not specific to municipalities and applies to any organisation that depends on governed knowledge.</p>
          <div className="card-grid four">{useCases.map(([title, text]) => <article key={title} className="site-card"><h3>{title}</h3><p>{text}</p></article>)}</div>
        </div>
      </section>

      <section id="demo" className="site-section demo-section">
        <div className="site-container split">
          <div>
            <p className="eyebrow">Request a demo</p>
            <h2>See BRI with your own questions in mind.</h2>
            <p className="section-lede">A demonstration uses a synthetic organisation and shows knowledge search with sources, evidence briefs, the organisation model and how access and administration are governed. No account is needed to request one.</p>
            <p className="section-lede">Prefer email? Write to <a href={`mailto:${BRS.contactEmail}`}>{BRS.contactEmail}</a>.</p>
          </div>
          <div className="site-card form-card"><DemoRequestForm /></div>
        </div>
      </section>
    </main>

    <footer className="site-footer">
      <div className="site-container footer-inner">
        <div className="footer-company">
          <CompanyLink className="footer-wordmark"><CompanyWordmark /></CompanyLink>
          <p>BRI is a product of {BRS.name}.<br />{BRS.street}, {BRS.postalCode} {BRS.city}, {BRS.country}<br />KvK {BRS.kvk} · VAT {BRS.vat}</p>
        </div>
        <nav aria-label="Footer" className="footer-links">
          <Link href="/login">Sign in</Link>
          <SupportLink />
          <a href="#demo">Request a demo</a>
          <a href={BRS.privacyUrl} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Privacy</a>
          <a href={`mailto:${BRS.contactEmail}`}>{BRS.contactEmail}</a>
        </nav>
      </div>
      <div className="site-container footer-base">© {BRS.name}</div>
    </footer>
  </div>;
}
