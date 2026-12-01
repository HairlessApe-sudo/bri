import Link from 'next/link';
import { PageHeading } from '@/components/data-state';

export default function Page() { return <><PageHeading eyebrow="WORKSPACE / INTELLIGENCE" title="Intelligence" description="Evidence-led understanding, grounded in your knowledge." /><section className="content-panel unavailable-panel"><p className="section-kicker">NOT AVAILABLE IN THIS RELEASE</p><h2>Analysis is not available yet</h2><p>Intelligence reports and generated analysis are not available in this release. Browse authorised knowledge records and inspect their source references instead.</p><Link className="solid-link" href="/knowledge">Explore knowledge →</Link></section></>; }
