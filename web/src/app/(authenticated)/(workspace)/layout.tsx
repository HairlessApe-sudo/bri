import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function WorkspaceLayout({children}:Readonly<{children:React.ReactNode}>) {
 await requireNavigationContext();
 return children;
}
