import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function IdentityLayout({children}:Readonly<{children:React.ReactNode}>) {
 await requireNavigationContext();
 return children;
}
