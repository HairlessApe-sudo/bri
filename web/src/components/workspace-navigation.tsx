'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

export const workspaceSections = [
  { key: 'dashboard', href: '/workspace', label: 'Dashboard', short: '01' },
  { key: 'organization', href: '/organization', label: 'Organisation', short: '02' },
  { key: 'knowledge', href: '/knowledge', label: 'Knowledge Base', short: '03' },
  { key: 'intelligence', href: '/intelligence', label: 'Decision Support', short: '04' },
  { key: 'administration', href: '/administration', label: 'Administration', short: '05' },
  { key: 'account', href: '/account', label: 'Account', short: '06' },
];

export function WorkspaceNavigation({ preview = false }: { preview?: boolean }) {
  const pathname = usePathname();
  return <nav aria-label={preview ? 'Preview navigation' : 'Main navigation'} className="main-nav">
    {workspaceSections.map(item => {
      const href = preview ? (item.key === 'dashboard' ? '/preview' : `/preview/${item.key}`) : item.href;
      const active = pathname === href || (href !== '/workspace' && href !== '/preview' && pathname.startsWith(`${href}/`));
      return <Link key={item.key} href={href} aria-current={active ? 'page' : undefined} className={`nav-link${active ? ' active' : ''}`}><span className="nav-index">{item.short}</span>{item.label}<span className="nav-arrow">↗</span></Link>;
    })}
  </nav>;
}
