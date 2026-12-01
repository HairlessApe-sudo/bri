import Link from 'next/link';
import { PageHeading } from '@/components/data-state';

export default function Page() { return <><PageHeading eyebrow="WORKSPACE / ADMINISTRATION" title="Administration" description="Workspace access and governance." /><section className="content-panel unavailable-panel"><p className="section-kicker">PROTECTED DIRECTORY</p><h2>User administration</h2><p>The user directory is available through its protected route. Access is determined by the BRI API; opening this page does not grant administrator permissions.</p><Link className="solid-link" href="/users">Open user directory →</Link></section></>; }
