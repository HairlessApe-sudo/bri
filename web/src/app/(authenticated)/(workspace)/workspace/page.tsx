import OperationalDashboard from '@/components/operational-dashboard';
import { availableWorkspaces } from '@/lib/workspace-registry.mjs';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
 const session=await requireNavigationContext();
 if(session.mode==='synthetic' || session.context.authorization.customers.length===1) return <OperationalDashboard />;
 const operational=availableWorkspaces(session.context).find(w=>w.id==='platform');
 return <><header className="page-heading"><p className="eyebrow">PLATFORM WORKSPACE / OVERVIEW</p><h1>Operational workspace</h1><p className="lede">Only implemented modules authorized for your explicit customer scope appear here.</p></header>
 <section className="content-panel"><h2>Your operational access</h2><p>No customer knowledge modules are assigned to this account. Platform administration does not grant customer knowledge access.</p><p>Use the workspace selector for Platform Administration, or My Account for your own identity.</p><p role="status">{Math.max(0,(operational?.navigation.length??1)-1)} operational modules available.</p></section></>;
}
