'use client';

import './workspace-shell.css';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useState, useEffect } from 'react';
import { availableWorkspaces, workspaceForPath, parseWorkspaceContext } from '@/lib/workspace-registry.mjs';
import { WorkspaceNavigation } from '@/components/workspace-navigation';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';
import { BriLogo, SupportLink } from '@/components/brand';
import { ConnectionStatus } from '@/components/connection-status';

const links = [
  { href: '/workspace', label: 'Dashboard', short: '01' },
  { href: '/organization', label: 'Organisation', short: '02' },
  { href: '/knowledge', label: 'Knowledge Base', short: '03' },
];
const directoryLink = { href: '/users', label: 'Users', short: '04' };
const accountLink = { href: '/account', label: 'Account', short: '06' };

type AuthMode = 'synthetic' | 'supabase';

export function AppShell({ children, authMode, workspace = 'customer', navigationContext, account, features = [] }: { children: React.ReactNode; authMode: AuthMode; workspace?: 'customer' | 'platform'; navigationContext?: ReturnType<typeof parseWorkspaceContext>; account?: { name: string; initials: string; roles: string[] }; features?: string[] }) {
  const pathname = usePathname();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const [lastWorkspace, setLastWorkspace] = useState('platform');
  const workspaces = navigationContext ? availableWorkspaces(navigationContext, features) : [];
  const activeWorkspace = workspaceForPath(pathname, workspaces, lastWorkspace);
  const selectedWorkspace = workspaces.find(item => item.id === activeWorkspace);
  const modular = Boolean(navigationContext);
  useEffect(() => {
    if (activeWorkspace && pathname !== '/account' && !pathname.startsWith('/account/')) setLastWorkspace(activeWorkspace);
  }, [activeWorkspace, pathname]);
  // Pending approval indicator for organisation administrators: requests by another administrator awaiting a decision.
  const [awaiting, setAwaiting] = useState(0);
  const administers = Boolean(selectedWorkspace?.navigation.some(item => item.id === 'administration'));
  useEffect(() => {
    if (!administers || authMode !== 'supabase') { setAwaiting(0); return; }
    let cancelled = false;
    const load = () => {
      void fetch('/api/workspace/customer-admin/approvals/summary', { credentials: 'same-origin', cache: 'no-store' })
        .then(r => (r.ok ? r.json() : null)).then(body => { if (!cancelled) setAwaiting(Number.isInteger(body?.awaiting) ? body.awaiting : 0); })
        .catch(() => undefined);
    };
    load();
    window.addEventListener('bri:approvals-changed', load);
    window.addEventListener('focus', load);
    const timer = window.setInterval(load, 60_000);
    return () => { cancelled = true; window.removeEventListener('bri:approvals-changed', load); window.removeEventListener('focus', load); window.clearInterval(timer); };
  }, [administers, authMode, pathname]);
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
  // A customer's own environment: visually distinct from BRS Platform Administration.
  const customer = hosted && navigationContext?.workspace === 'customer';
  const organisationName = navigationContext?.organisation?.name ?? null;
  const singleWorkspace = workspaces.length === 1;
  return <div className={customer ? 'app-frame theme-customer' : 'app-frame'} data-workspace={customer ? 'customer' : platform ? 'platform' : 'local'}>
    <aside className="sidebar">
      <Link href="/workspace" className="brand" aria-label="BRI workspace"><BriLogo className="brand-logo" /></Link>
      {navigationContext && singleWorkspace ? <div className="environment workspace-identity"><span className="small-label">{customer ? 'CUSTOMER WORKSPACE' : 'WORKSPACE'}</span><strong>{customer ? (organisationName ?? 'Your organisation') : workspaceLabel}</strong></div> : navigationContext ? <div className="environment workspace-selector-container"><label htmlFor="workspace-selector">Workspace<select id="workspace-selector" aria-label="Workspace" value={activeWorkspace ?? ''} disabled={loggingOut} onChange={event => {
        const next=workspaces.find(item=>item.id===event.target.value);
        if(!next) return;
        setLastWorkspace(next.id);router.push(next.navigation[0]?.href ?? '/workspace');
      }}>{workspaces.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label></div> : <div className="environment"><span className="environment-dot" />{hosted ? workspaceLabel : 'Synthetic development'}</div>}
      <p className="nav-label">WORKSPACE</p>
      {navigationContext ? <nav aria-label="Main navigation" className="main-nav">
        {selectedWorkspace?.navigation.map((item,index)=>{const current=pathname===item.href||(item.id!=='overview'&&pathname.startsWith(`${item.href}/`));return <Link key={item.id} href={item.href!} aria-current={current?'page':undefined} className={current?'nav-link active':'nav-link'}><span className="nav-index">{String(index+1).padStart(2,'0')}</span>{item.label}{item.id==='administration'&&awaiting>0&&<span className="nav-badge" data-approvals={awaiting} aria-label={`${awaiting} ${awaiting===1?'approval':'approvals'} waiting`}>{awaiting}</span>}<span className="nav-arrow">↗</span></Link>;})}
        <Link href="/account" className={pathname.startsWith('/account')?'nav-link active':'nav-link'} aria-current={pathname==='/account'?'page':undefined}><span className="nav-index">↳</span>My Account</Link>
      </nav> : !platform ? <WorkspaceNavigation /> : <nav aria-label="Main navigation" className="main-nav">
        {(platform ? [links[0], accountLink] : hosted ? [...links, directoryLink] : links).map((item) => <Link key={item.href} href={item.href} aria-current={pathname === item.href ? 'page' : undefined} className={pathname === item.href || (item.href !== '/workspace' && pathname.startsWith(`${item.href}/`)) ? 'nav-link active' : 'nav-link'}>
          <span className="nav-index">{item.short}</span>{item.label}<span className="nav-arrow">↗</span>
        </Link>)}
      </nav>}
      {hosted && account ? <div className="sidebar-bottom sidebar-account">
          <span className="account-avatar" aria-hidden="true">{account.initials}</span>
          <span className="account-text"><strong className="account-name">{account.name}</strong>
            <span className="account-roles">{account.roles.length ? account.roles.join(' · ') : 'No role assigned'}</span>
            <Link className="account-link" href="/account">My account</Link></span>
        </div>
        : !hosted ? <div className="sidebar-bottom"><span className="small-label">LOCAL INSTANCE</span><span className="instance-address">127.0.0.1</span><span className="sidebar-footnote">Development identity and permissions are selected by the local server configuration.</span></div> : null}
    </aside>
    <main className="main-area">
      <header className="topbar"><span className="breadcrumb">BRI <span>/</span> {customer ? (organisationName ?? 'My Workspace') : selectedWorkspace?.name ?? (platform ? 'Platform' : 'Workspace')}</span>{customer ? <ConnectionStatus /> : <span className="topbar-status"><i /> {hosted ? 'Authenticated' : 'Local environment'}</span>}<SupportLink className="topbar-support" />{hosted && <button className="logout-button" type="button" onClick={logout} disabled={loggingOut}>{loggingOut ? 'Signing out…' : 'Sign out'}</button>}</header>
      {logoutError && <p className="logout-error" role="alert">{logoutError}</p>}
      <div className="page-content">{children}</div>
      <footer className="page-footer"><span>BRI · {customer ? (organisationName ?? workspaceLabel) : hosted ? workspaceLabel : 'Synthetic development environment'} · Black Raven Studios</span><span>{hosted ? (customer ? 'Your organisation\u2019s private workspace' : 'Access is checked for every request') : 'All records served by the local backend'}</span></footer>
    </main>
  </div>;
}
