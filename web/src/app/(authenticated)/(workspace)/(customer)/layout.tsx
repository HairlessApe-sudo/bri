import { requireNavigationContext } from '@/lib/navigation-session';
export const dynamic='force-dynamic';
export default async function CustomerLayout({children}:Readonly<{children:React.ReactNode}>) {
 await requireNavigationContext('customer');
 return children;
}
