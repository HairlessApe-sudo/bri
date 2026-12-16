import { AppShell } from '@/components/app-shell';
import { readOwnAccountIdentity, requireNavigationContext } from '@/lib/navigation-session';
import { applicationRoles, displayName, initials } from '@/lib/account-profile.mjs';
import { enabledFeatures } from '@/lib/workspace-features.mjs';
export const dynamic = 'force-dynamic';

// One common layout retains shell state across workspace and My Account routes.
export default async function AuthenticatedLayout({children}:Readonly<{children:React.ReactNode}>) {
  const session=await requireNavigationContext();
  if(session.mode==='synthetic') return <AppShell authMode="synthetic">{children}</AppShell>;
  const identity=await readOwnAccountIdentity();
  // Signed-in person for the sidebar: the account's own name and its server-resolved roles. No identifiers.
  const account={name:displayName(identity ?? {}),initials:initials(identity ?? {}),roles:applicationRoles(session.context)};
  return <AppShell authMode="supabase" workspace={session.context.workspace} navigationContext={session.context} account={account} features={enabledFeatures()}>{children}</AppShell>;
}
