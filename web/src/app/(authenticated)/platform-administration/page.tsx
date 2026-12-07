import { PlatformWorkspace } from '@/components/platform-workspace';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function Page() {
 const session=await requireNavigationContext('platform');
 if(session.mode==='synthetic') return <p>Platform Administration requires native platform authorization.</p>;
 const status=session.context.noordlicht;
 if(!status) return <p role="alert">Current platform status is unavailable.</p>;
 return <PlatformWorkspace status={status} />;
}
