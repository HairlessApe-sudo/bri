import Link from 'next/link';
import { PageHeading } from '@/components/data-state';

export default function Page() { return <><PageHeading eyebrow="WORKSPACE / ACCOUNT" title="Account" description="A dedicated place for your identity and access." /><section className="content-panel unavailable-panel"><p className="section-kicker">NOT AVAILABLE IN THIS RELEASE</p><h2>Account settings unavailable</h2><p>Profile editing and account settings are not available in this release. Use Sign out in the workspace header to end this session. Password recovery remains a separate secure flow.</p><Link className="solid-link" href="/auth/recover">Account recovery →</Link></section></>; }
