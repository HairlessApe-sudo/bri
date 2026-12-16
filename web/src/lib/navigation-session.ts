import 'server-only';
import { cache } from 'react';
import { redirect } from 'next/navigation';
import { readWorkspaceContext, resolveUiAuthMode } from '@/lib/backend-proxy.mjs';
import { AWAITING_ACTIVATION, loginRoute, readWorkspaceAuth } from '@/lib/auth-flow.mjs';
import { createSupabaseServerClient, supabaseEnvironmentReady } from '@/lib/supabase/server';
import { WORKSPACE_HOME } from '@/lib/routes.mjs';
import { profileNames } from '@/lib/account-profile.mjs';

// React request-scoped memoization: never a cross-request/user/tenant cache.
// This resolves current authorization; it never creates or renews a BRI session.
const acquire = cache(async () => {
  const start = performance.now();
  let mode: string;
  try { mode = resolveUiAuthMode(process.env); }
  catch { redirect('/login?reason=auth-not-configured'); }
  if (mode === 'synthetic') return { mode: 'synthetic' as const };
  if (!supabaseEnvironmentReady()) redirect('/login?reason=auth-not-configured');
  let client: Awaited<ReturnType<typeof createSupabaseServerClient>>;
  try { client = await createSupabaseServerClient(); }
  catch { redirect(loginRoute('auth-unavailable')); }
  const auth = await (async () => {
    try { return await readWorkspaceAuth(client.auth); }
    catch { return { reason: 'auth-unavailable' }; }
  })();
  if (auth.reason || !('accessToken' in auth) || !auth.accessToken) {
    if (auth.reason === 'auth-unavailable') console.warn('[BRI_WORKSPACE_UNAVAILABLE] provider-proof');
    redirect(loginRoute(auth.reason));
  }
  if (auth.destination !== WORKSPACE_HOME) redirect(auth.destination ?? loginRoute('auth-unavailable'));
  const proofMs = performance.now() - start;
  const context = await readWorkspaceContext(auth.accessToken);
  if (!('authorization' in context)) {
    if (context.reason === 'auth-unavailable') console.warn('[BRI_WORKSPACE_UNAVAILABLE] native-context', Math.round(performance.now() - start - proofMs));
    // Fully signed in, access in place, organisation not active (yet): the onboarding status, not a sign-in error.
    if (context.reason === 'no-tenant-access') redirect(AWAITING_ACTIVATION);
    redirect(loginRoute(context.reason));
  }
  console.info('[BRI_WORKSPACE_TIMING]', JSON.stringify({ build:'workspace-context-v1',proof_ms:Math.round(proofMs),native_context_ms:Math.round(performance.now()-start-proofMs),total_ms:Math.round(performance.now()-start) }));
  return { mode: 'supabase' as const, context, client, accessToken: auth.accessToken };
});

// Deliberately excludes the private SDK client and bearer from Client Component props.
export const readNavigationSession = cache(async () => {
  const session = await acquire();
  if (session.mode === 'synthetic') return { mode: 'synthetic' as const };
  return { mode: 'supabase' as const, context: session.context };
});

export async function requireNavigationContext(requirement?: 'platform' | 'customer') {
  const session = await readNavigationSession();
  if (session.mode === 'synthetic') return session;
  if (requirement === 'platform' && !session.context.authorization.platform_administrator) redirect(`${WORKSPACE_HOME}?reason=access-denied`);
  if (requirement === 'customer' && session.context.authorization.customers.length !== 1) redirect(`${WORKSPACE_HOME}?reason=no-customer-access`);
  return session;
}

export async function readPlatformCustomers(id?: string) {
  const session = await acquire();
  if (session.mode !== 'supabase' || !session.context.authorization.platform_administrator) return [];
  const { platformCustomers } = await import('./platform-customers');
  return platformCustomers(session.context, session.accessToken, id);
}

// The signed-in account's own profile, for the sidebar and My Account. No account identifiers leave this
// function. Deduplicated within one server request (layout and page both read it).
export const readOwnAccountIdentity = cache(async () => {
  try {
    const session = await acquire();
    if (session.mode === 'synthetic') return null;
    const { data, error } = await session.client.auth.getUser(session.accessToken);
    if (error || !data.user) return null;
    const verifiedAuthenticators = (data.user.factors ?? []).filter(f => f.factor_type === 'totp' && f.status === 'verified').length;
    return { email: data.user.email ?? null, emailConfirmed: Boolean(data.user.email_confirmed_at), ...profileNames(data.user.user_metadata),
      authenticatorConfigured: verifiedAuthenticators > 0 };
  } catch { return null; }
});

// 0009 insight reads: platform sessions only; the BRI API and database authorize again.
export async function readCustomerStructure(tenant: string) {
  const session = await acquire();
  if (session.mode !== 'supabase' || !session.context.authorization.platform_administrator) return null;
  const { customerStructure } = await import('./platform-customers');
  return customerStructure(session.accessToken, tenant);
}

export async function readCustomerAudit(tenant: string, options: { type?: string; before?: string; beforeId?: string; limit?: number } = {}) {
  const session = await acquire();
  if (session.mode !== 'supabase' || !session.context.authorization.platform_administrator) return null;
  const { customerAudit } = await import('./platform-customers');
  return customerAudit(session.accessToken, tenant, options);
}

// 0012 platform audit history and its administrator filter: platform sessions only.
export async function readPlatformAudit(filters: import('./platform-customers').PlatformAuditFilters, limit?: number) {
  const session = await acquire();
  if (session.mode !== 'supabase' || !session.context.authorization.platform_administrator) return null;
  const { platformAudit } = await import('./platform-customers');
  return platformAudit(session.accessToken, filters, limit);
}

export async function readAdministratorOptions(tenant: string) {
  const session = await acquire();
  if (session.mode !== 'supabase' || !session.context.authorization.platform_administrator) return [];
  const { customerAdministratorOptions } = await import('./platform-customers');
  return customerAdministratorOptions(session.accessToken, tenant);
}
