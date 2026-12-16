import OperationalDashboard from '@/components/operational-dashboard';
import { CustomerWorkspace } from '@/components/customer-workspace';
import { availableWorkspaces } from '@/lib/workspace-registry.mjs';
import { enabledFeatures } from '@/lib/workspace-features.mjs';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
 const session=await requireNavigationContext();
 // Local synthetic development keeps its own dashboard; it is never served by a hosted build.
 if(session.mode==='synthetic') return <OperationalDashboard />;
 if(session.context.workspace==='customer' && session.context.authorization.customers.length===1) {
  const customer=session.context.authorization.customers[0];
  return <CustomerWorkspace organisationName={session.context.organisation?.name ?? null} administrator={customer.administrator} permissions={customer.permissions}
    features={enabledFeatures()} enabledModules={session.context.modules ?? null} />;
 }
 const operational=availableWorkspaces(session.context).find(w=>w.id==='platform');
 return <><header className="page-heading"><p className="eyebrow">MY WORKSPACE / OVERVIEW</p><h1>My workspace</h1><p className="lede">Your platform account is not a member of any customer organisation.</p></header>
 <section className="content-panel"><h2>Your operational access</h2><p>No customer modules are assigned to this account. BRS Platform Administration does not grant access to customer knowledge, documents or data.</p><p>Use the workspace selector for BRS Platform Administration, or My Account for your own identity.</p><p role="status">{Math.max(0,(operational?.navigation.length??1)-1)} operational modules available.</p></section></>;
}
