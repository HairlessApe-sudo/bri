'use client';

import './workspace-shell.css';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useState, useEffect } from 'react';
import { availableWorkspaces, workspaceForPath, parseWorkspaceContext } from '@/lib/workspace-registry.mjs';
import { WorkspaceNavigation } from '@/components/workspace-navigation';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';
import { BriLogo, SupportLink } from '@/components/brand';

const links = [
  { href: '/workspace', label: 'Dashboard', short: '01' },
  { href: '/organization', label: 'Organisation', short: '02' },
  { href: '/knowledge', label: 'Knowledge Base', short: '03' },
];
const directoryLink = { href: '/users', label: 'Users', short: '04' };
const accountLink = { href: '/account', label: 'Account', short: '06' };

type AuthMode = 'synthetic' | 'supabase';

export function AppShell({ children, authMode, workspace = 'customer', navigationContext }: { children: React.ReactNode; authMode: AuthMode; workspace?: 'customer' | 'platform'; navigationContext?: ReturnType<typeof parseWorkspaceContext> }) {
  const pathname = usePathname();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const [lastWorkspace, setLastWorkspace] = useState('platform');
  const workspaces = navigationContext ? availableWorkspaces(navigationContext) : [];
  const activeWorkspace = workspaceForPath(pathname, workspaces, lastWorkspace);
  const selectedWorkspace = workspaces.find(item => item.id === activeWorkspace);
  const modular = Boolean(navigationContext);
  useEffect(() => {
    if (activeWorkspace && pathname !== '/account' && !pathname.startsWith('/account/')) setLastWorkspace(activeWorkspace);
  }, [activeWorkspace, pathname]);
  useEffect(() => {
    if (!modular || authMode !== 'supabase') return;
    // UI metadata only. Every protected operation still checks current native
    // authorization; no response data or backend authority is cached here.
    const refresh = () => { if (document.visibilityState === 'visible') router.refresh(); };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    const timer = window.setInterval(refresh, 60_000);
    return () => { window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh); window.clearInterval(timer); };
  }, [authMode, modular, router]);

  async function logout() {
    if (authMode !== 'supabase' || loggingOut) return;
    setLoggingOut(true);
    setLogoutError('');
    let sessionRevoked = false;
    try {
      const response = await fetch('/api/bri/v1/auth/session', {
        method: 'DELETE',
        credentials: 'same-origin',
        cache: 'no-store',
      });
      sessionRevoked = response.ok;
    } catch {
      sessionRevoked = false;
    }
    try {
      const { error } = await createSupabaseBrowserClient().auth.signOut({ scope: 'local' });
      if (error) throw error;
      router.replace(sessionRevoked ? '/login' : '/login?reason=session-cleanup-pending');
      router.refresh();
    } catch {
      setLogoutError('Sign-out could not be confirmed. Retry after checking your connection.');
      setLoggingOut(false);
    }
  }

  const hosted = authMode === 'supabase';
  const platform = hosted && workspace === 'platform';
  const workspaceLabel = selectedWorkspace?.name ?? (platform ? 'Platform workspace' : 'Authenticated workspace');
  return <div className="app-frame">
    <aside className="sidebar">
      <Link href="/workspace" className="brand" aria-label="BRI workspace"><BriLogo className="brand-logo" /></Link>
      {navigationContext ? <div className="environment workspace-selector-container"><label htmlFor="workspace-selector">Workspace<select id="workspace-selector" aria-label="Workspace" value={activeWorkspace ?? ''} disabled={loggingOut} onChange={event => {
        const next=workspaces.find(item=>item.id===event.target.value);
        if(!next) return;
        setLastWorkspace(next.id);router.push(next.navigation[0]?.href ?? '/workspace');
      }}>{workspaces.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label></div> : <div className="environment"><span className="environment-dot" />{hosted ? workspaceLabel : 'Synthetic development'}</div>}
      <p className="nav-label">WORKSPACE</p>
      {navigationContext ? <nav aria-label="Main navigation" className="main-nav">
        {selectedWorkspace?.navigation.map((item,index)=>{const current=pathname===item.href||(item.id!=='overview'&&pathname.startsWith(`${item.href}/`));return <Link key={item.id} href={item.href!} aria-current={current?'page':undefined} className={current?'nav-link active':'nav-link'}><span className="nav-index">{String(index+1).padStart(2,'0')}</span>{item.label}<span className="nav-arrow">↗</span></Link>;})}
        <Link href="/account" className={pathname.startsWith('/account')?'nav-link active':'nav-link'} aria-current={pathname==='/account'?'page':undefined}><span className="nav-index">↳</span>My Account</Link>
      </nav> : !platform ? <WorkspaceNavigation /> : <nav aria-label="Main navigation" className="main-nav">
        {(platform ? [links[0], accountLink] : hosted ? [...links, directoryLink] : links).map((item) => <Link key={item.href} href={item.href} aria-current={pathname === item.href ? 'page' : undefined} className={pathname === item.href || (item.href !== '/workspace' && pathname.startsWith(`${item.href}/`)) ? 'nav-link active' : 'nav-link'}>
          <span className="nav-index">{item.short}</span>{item.label}<span className="nav-arrow">↗</span>
        </Link>)}
      </nav>}
      <div className="sidebar-bottom"><span className="small-label">{hosted ? 'ACCESS MODEL' : 'LOCAL INSTANCE'}</span><span className="instance-address">{hosted ? 'Server-resolved' : '127.0.0.1'}</span><span className="sidebar-footnote">{hosted ? (platform ? 'This platform view does not grant tenant access.' : 'Tenant membership and permissions are resolved by the BRI API.') : 'Development identity and permissions are selected by the local server configuration.'}</span></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><span className="breadcrumb">BRI <span>/</span> {selectedWorkspace?.name ?? (platform ? 'Platform' : 'Workspace')}</span><span className="topbar-status"><i /> {hosted ? 'Authenticated' : 'Local environment'}</span><SupportLink className="topbar-support" />{hosted && <button className="logout-button" type="button" onClick={logout} disabled={loggingOut}>{loggingOut ? 'Signing out…' : 'Sign out'}</button>}</header>
      {logoutError && <p className="logout-error" role="alert">{logoutError}</p>}
      <div className="page-content">{children}</div>
      <footer className="page-footer"><span>BRI · {hosted ? workspaceLabel : 'Synthetic development environment'} · Black Raven Studios</span><span>{hosted ? 'Authorization is enforced by FastAPI and PostgreSQL' : 'All records served by the local FastAPI backend'}</span></footer>
    </main>
  </div>;
}
