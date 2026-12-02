import Link from 'next/link';
import { PageHeading } from '@/components/data-state';
import { readBackendReadiness } from '@/lib/backend-proxy.mjs';

export const dynamic = 'force-dynamic';

export default async function Page() {
  const readiness = await readBackendReadiness();
  return <>
    <PageHeading eyebrow="WORKSPACE / ADMINISTRATION" title="Administration" description="Workspace access, directory and service connectivity." />
    <section className="content-panel">
      <p className="section-kicker">PROTECTED DIRECTORY</p><h2>User administration</h2>
      <p className="panel-copy">Read the account directory through the existing protected interface. Each request is independently authorised; opening this page grants no administrator permissions.</p>
      <Link className="solid-link" href="/users">Open user directory →</Link>
    </section>
    <section className="content-panel" aria-labelledby="backend-status-title">
      <p className="section-kicker">LIVE SERVER CONNECTION CHECK</p><h2 id="backend-status-title">Backend connectivity</h2>
      <p role="status">{readiness.status === 'ready' ? 'The configured backend passed its readiness check.' : 'The configured backend is unavailable or not configured. Live operations remain unavailable; no example data is substituted.'}</p>
      <p className="panel-copy">Readiness does not establish your account permissions or qualify every workflow. Refresh this page to repeat the server-side check.</p>
    </section>
    <section className="content-panel"><h2>Governed changes</h2><p className="panel-copy">Role changes, account provisioning, tenant activation and recovery require separately authorised operational procedures. They are not enabled by this read-only workspace.</p><Link className="text-link" href="/account">View your verified account →</Link></section>
  </>;
}
