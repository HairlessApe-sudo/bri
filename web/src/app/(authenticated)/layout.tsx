import { AppShell } from '@/components/app-shell';
import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic = 'force-dynamic';

// One common layout retains shell state across workspace and My Account routes.
export default async function AuthenticatedLayout({children}:Readonly<{children:React.ReactNode}>) {
  const session=await requireNavigationContext();
  if(session.mode==='synthetic') return <AppShell authMode="synthetic">{children}</AppShell>;
  return <AppShell authMode="supabase" workspace={session.context.workspace} navigationContext={session.context}>{children}</AppShell>;
}
