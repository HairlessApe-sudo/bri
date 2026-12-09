import { PlatformWorkspace } from '@/components/platform-workspace';
import { requireNavigationContext } from '@/lib/navigation-session';

export const dynamic = 'force-dynamic';

export default async function CustomersPage() {
  const session = await requireNavigationContext('platform');
  if (session.mode === 'synthetic') return <p>Customers requires native platform authorization.</p>;
  if (!session.context.noordlicht) return <p role="alert">Current customer status is unavailable.</p>;
  return <PlatformWorkspace view="customers" status={session.context.noordlicht} />;
}
