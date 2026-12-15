'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import { accountSetupRequired } from '@/lib/auth-flow.mjs';
import { PASSWORD_RULE, passwordAcceptable } from '@/lib/customer-onboarding-client.mjs';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

type Phase = 'checking' | 'ready' | 'saving' | 'unavailable';

export function AccountSetupForm({ enabled }: { enabled: boolean }) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>('checking');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) { setPhase('unavailable'); return; }
    let cancelled = false;
    (async () => {
      const auth = createSupabaseBrowserClient().auth;
      // An invitation link returns the session in the URL fragment; take it and remove it from the address bar.
      const fragment = new URLSearchParams(window.location.hash.slice(1));
      const access = fragment.get('access_token'); const refresh = fragment.get('refresh_token');
      if (access && refresh) {
        window.history.replaceState(null, '', window.location.pathname);
        const { error: sessionError } = await auth.setSession({ access_token: access, refresh_token: refresh });
        if (sessionError) { if (!cancelled) setPhase('unavailable'); return; }
      }
      const { data: userData } = await auth.getUser();
      if (!userData?.user) { router.replace('/login?reason=session-expired'); return; }
      if (!accountSetupRequired(userData.user.app_metadata)) { router.replace('/auth/administrator-confirmation'); return; }
      const { data: assurance } = await auth.mfa.getAuthenticatorAssuranceLevel();
      const { data: factors } = await auth.mfa.listFactors();
      const verified = Boolean(factors?.totp?.some(f => f.status === 'verified'));
      if (!verified) { router.replace('/auth/mfa/enroll'); return; }
      if (assurance?.currentLevel !== 'aal2') { router.replace('/auth/mfa/challenge'); return; }
      if (!cancelled) setPhase('ready');
    })().catch(() => { if (!cancelled) setPhase('unavailable'); });
    return () => { cancelled = true; };
  }, [enabled, router]);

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
      setPassword(''); setRepeat('');
      await createSupabaseBrowserClient().auth.refreshSession();
      router.replace('/auth/administrator-confirmation');
    } catch { setError('Your password could not be saved. Nothing was changed; try again.'); setPhase('ready'); }
  }

  if (phase === 'checking') return <p className="auth-notice" role="status">Checking your account…</p>;
  if (phase === 'unavailable') return <p className="auth-error" role="alert">Account setup is not available right now. If your invitation has expired, ask your BRI platform administrator for a new one. <a href="/login">Back to sign in</a></p>;
  return <form className="auth-form" onSubmit={submit} noValidate>
    <label>New password<input type="password" autoComplete="new-password" value={password} maxLength={128} onChange={e => { setPassword(e.target.value); setError(null); }} /></label>
    <label>Repeat new password<input type="password" autoComplete="new-password" value={repeat} maxLength={128} onChange={e => { setRepeat(e.target.value); setError(null); }} /></label>
    <p className="field-hint">{PASSWORD_RULE}</p>
    {error && <p className="auth-error" role="alert">{error}</p>}
    <button className="auth-submit" type="submit" disabled={phase === 'saving'}>{phase === 'saving' ? 'Saving…' : 'Save password and continue'}</button>
  </form>;
}
