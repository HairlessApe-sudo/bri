'use client';

import { useState } from 'react';
import { ONBOARDING_CONTINUATION_KEY } from '@/lib/auth-flow.mjs';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

// Leaves an unfinished sign-in, setup or recovery and starts again on the sign-in page. It ends the
// half-completed sign-in in this browser only (local scope: other devices and sessions are untouched) and
// discards the setup marker, so the next sign-in starts clean. If ending it fails, the page still opens.
export function BackToSignIn({ label = 'Back to sign in', className = 'auth-back' }: { label?: string; className?: string }) {
  const [leaving, setLeaving] = useState(false);
  async function leave(event: React.MouseEvent<HTMLAnchorElement>) {
    event.preventDefault();
    if (leaving) return;
    setLeaving(true);
    try { window.sessionStorage.removeItem(ONBOARDING_CONTINUATION_KEY); } catch { /* storage unavailable */ }
    try { await createSupabaseBrowserClient().auth.signOut({ scope: 'local' }); } catch { /* the sign-in page opens anyway */ }
    window.location.assign('/login');
  }
  return <a className={className} href="/login" onClick={leave} aria-busy={leaving}>
    <span aria-hidden="true">←</span> {leaving ? 'Returning to sign in…' : label}
  </a>;
}
