'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import { ADMINISTRATOR_CONFIRMATION, ONBOARDING_CONTINUATION_KEY, accountSetupRequired } from '@/lib/auth-flow.mjs';
import { PASSWORD_RULE, passwordAcceptable } from '@/lib/customer-onboarding-client.mjs';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

type Phase = 'checking' | 'link' | 'opening' | 'ready' | 'saving' | 'expired' | 'unavailable';
const TOKEN = /^[A-Za-z0-9_-]{16,256}$/;

// Steps for an administrator account BRI prepared: 1. open the single-use setup link (or sign in with a
// temporary password), 2. choose a password, 3. set up the authenticator app, 4. confirm administrator access.
export function AccountSetupForm({ enabled }: { enabled: boolean }) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>('checking');
  const [token, setToken] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState<string | null>(null);
  const [userId, setUserId] = useState<string | null>(null);

  async function continueWithAccount(cancelled = () => false) {
    const auth = createSupabaseBrowserClient().auth;
    const { data: userData } = await auth.getUser();
    if (!userData?.user) { router.replace('/login?reason=session-expired'); return; }
    setEmail(userData.user.email ?? null);
    setUserId(userData.user.id);
    if (!accountSetupRequired(userData.user.app_metadata)) { router.replace(ADMINISTRATOR_CONFIRMATION); return; }
    const { data: factors } = await auth.mfa.listFactors();
    const verified = Boolean(factors?.totp?.some(f => f.status === 'verified'));
    if (verified) {
      // An account that already has an authenticator verifies it before changing its password.
      const { data: assurance } = await auth.mfa.getAuthenticatorAssuranceLevel();
      if (assurance?.currentLevel !== 'aal2') { router.replace('/auth/mfa/challenge'); return; }
    }
    if (!cancelled()) setPhase('ready');
  }

  useEffect(() => {
    if (!enabled) { setPhase('unavailable'); return; }
    let cancelled = false;
    const params = new URLSearchParams(window.location.search);
    const linkToken = params.get('token_hash');
    if (linkToken !== null || params.has('type')) {
      // Keep the one-time token out of the address bar, history and any later referrer.
      window.history.replaceState(null, '', window.location.pathname);
      if (params.get('type') === 'recovery' && linkToken && TOKEN.test(linkToken)) { setToken(linkToken); setPhase('link'); }
      else setPhase('expired');
      return;
    }
    continueWithAccount(() => cancelled).catch(() => { if (!cancelled) setPhase('unavailable'); });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);

  // The link is used only here, on an explicit click: mail scanners that open links do not consume it.
  async function openLink() {
    if (!token) return;
    setPhase('opening'); setError(null);
    try {
      const auth = createSupabaseBrowserClient().auth;
      await auth.signOut({ scope: 'local' }).catch(() => {});  // never continue in another account's session
      const { error: verifyError } = await auth.verifyOtp({ token_hash: token, type: 'recovery' });
      setToken(null);
      if (verifyError) { setPhase('expired'); return; }
      await continueWithAccount();
    } catch { setPhase('expired'); }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!passwordAcceptable(password)) { setError(PASSWORD_RULE); return; }
    if (password !== repeat) { setError('The two passwords are not the same.'); return; }
    setPhase('saving'); setError(null);
    try {
      const response = await fetch('/api/account/initial-password', {
        method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ password }),
      });
      if (response.status !== 200) {
        let detail = 'Your password could not be saved. Nothing was changed; try again.';
        try { const body = await response.json(); if (typeof body?.message === 'string') detail = body.message; } catch { /* keep default */ }
        setError(detail); setPhase('ready'); return;
      }
      // The provider ends every session of an account whose password is changed by an administrator call, so
      // continue in a new session signed in with the new password (password evidence for BRI as well). Where the
      // provider requires a bot check for sign-in, the administrator signs in once on the sign-in page instead.
      const chosen = password;
      setPassword(''); setRepeat('');
      try {
        const auth = createSupabaseBrowserClient().auth;
        try { if (userId) window.sessionStorage.setItem(ONBOARDING_CONTINUATION_KEY, userId); } catch { /* the onboarding page is reached anyway */ }
        await auth.signOut({ scope: 'local' }).catch(() => {});
        const signedIn = email ? await auth.signInWithPassword({ email, password: chosen }) : null;
        if (!signedIn || signedIn.error || !signedIn.data?.session) { router.replace('/login?reason=account-password-set'); return; }
        const { data: factors } = await auth.mfa.listFactors();
        router.replace(factors?.totp?.some(f => f.status === 'verified') ? '/auth/mfa/challenge' : '/auth/mfa/enroll');
      } catch { router.replace('/login?reason=account-password-set'); }
    } catch { setError('Your password could not be saved. Nothing was changed; try again.'); setPhase('ready'); }
  }

  if (phase === 'checking' || phase === 'opening') return <p className="auth-notice" role="status">{phase === 'opening' ? 'Opening your setup link…' : 'Checking your account…'}</p>;
  if (phase === 'unavailable') return <p className="auth-error" role="alert">Account setup is not available right now. Try again later or contact BRI support.</p>;
  if (phase === 'expired') return <div className="auth-error" role="alert"><p><strong>This setup link has expired or has already been used.</strong></p>
    <p>Ask your Black Raven Studios contact or BRI support for new onboarding instructions. A new link replaces this one. If you already chose your password, <a href="/login">sign in</a> instead.</p></div>;
  if (phase === 'link') return <div className="auth-form">
    <ol className="setup-steps"><li><strong>Choose your password</strong></li><li>Set up your authenticator app</li><li>Confirm your administrator access</li></ol>
    <p className="field-hint">Your personal setup link works once. Choose Continue when you are ready to set your password.</p>
    <button className="auth-submit" type="button" onClick={() => void openLink()}>Continue</button>
  </div>;
  return <form className="auth-form" onSubmit={submit} noValidate>
    <ol className="setup-steps"><li><strong>Choose your password</strong></li><li>Set up your authenticator app</li><li>Confirm your administrator access</li></ol>
    <label>New password<input type="password" autoComplete="new-password" value={password} maxLength={128} onChange={e => { setPassword(e.target.value); setError(null); }} /></label>
    <label>Repeat new password<input type="password" autoComplete="new-password" value={repeat} maxLength={128} onChange={e => { setRepeat(e.target.value); setError(null); }} /></label>
    <p className="field-hint">{PASSWORD_RULE}</p>
    {error && <p className="auth-error" role="alert">{error}</p>}
    <button className="auth-submit" type="submit" disabled={phase === 'saving'}>{phase === 'saving' ? 'Saving…' : 'Save password and continue'}</button>
  </form>;
}
