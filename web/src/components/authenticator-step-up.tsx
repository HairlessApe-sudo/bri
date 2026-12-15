'use client';

import { useCallback, useRef, useState, type FormEvent } from 'react';
import { totpFreshness, verifyTotpChallenge } from '@/lib/auth-flow.mjs';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

// Inline authenticator verification for sensitive customer administration operations. The form the user is
// working in stays on screen with its input; after a successful code the original action continues.
export function useAuthenticatorStepUp(windowSeconds = 840) {
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const settle = useRef<((ok: boolean) => void) | null>(null);

  const close = useCallback((ok: boolean) => {
    setOpen(false); setCode(''); setError(null);
    settle.current?.(ok); settle.current = null;
  }, []);

  // Resolves true when the session holds a TOTP verification fresh enough for the operation.
  const ensureFresh = useCallback(async (force = false): Promise<boolean> => {
    if (!force) {
      try {
        const auth = createSupabaseBrowserClient().auth;
        const { data } = await auth.getSession();
        const token = data?.session?.access_token;
        if (token) {
          const { data: claimsData } = await auth.getClaims(token);
          if (totpFreshness(claimsData?.claims, Date.now() / 1000, windowSeconds) === 'fresh') return true;
        }
      } catch { /* fall through to the prompt */ }
    }
    return new Promise<boolean>(resolve => { settle.current = resolve; setError(null); setCode(''); setOpen(true); });
  }, [windowSeconds]);

  async function verify(event: FormEvent) {
    event.preventDefault();
    if (verifying || !/^\d{6}$/.test(code.trim())) { setError('Enter the 6-digit code from your authenticator app.'); return; }
    setVerifying(true); setError(null);
    try {
      const outcome = await verifyTotpChallenge(createSupabaseBrowserClient().auth.mfa, code);
      if (outcome === '/auth/mfa/enroll') { setError('No verified authenticator is registered for this account.'); return; }
      close(true);
    } catch (failure) {
      void failure; setError('That code was not accepted. Check the code and try again.');
    } finally { setVerifying(false); }
  }

  const prompt = open ? <form className="confirm-panel step-up-panel" role="dialog" aria-modal="false" aria-labelledby="step-up-title" onSubmit={verify} noValidate>
    <h3 id="step-up-title">Verify with your authenticator</h3>
    <p>Enter the code from your authenticator app to continue. Everything you entered is kept, and the change is made right after verification.</p>
    <label className="admin-field" htmlFor="step-up-code">Authenticator code
      <input id="step-up-code" className="mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} autoFocus
        aria-invalid={error ? true : undefined} aria-describedby={error ? 'step-up-error' : undefined}
        onChange={event => { setCode(event.target.value.replace(/\D/g, '')); setError(null); }} />
      {error && <span className="field-error" id="step-up-error" role="alert">{error}</span>}</label>
    <div className="admin-form-actions">
      <button className="admin-button" type="submit" disabled={verifying}>{verifying ? 'Verifying…' : 'Verify and continue'}</button>
      <button className="admin-button secondary" type="button" onClick={() => close(false)} disabled={verifying}>Cancel</button>
    </div>
  </form> : null;

  return { ensureFresh, prompt };
}

// Run a sensitive request with a fresh TOTP. If the server still refuses (403: e.g. clock difference or a
// verification that expired while the form was open), ask once more and retry once. 401 (ended session)
// is never retried here.
export async function withStepUp<T extends { status: number }>(ensureFresh: (force?: boolean) => Promise<boolean>,
  send: () => Promise<T>): Promise<T | null> {
  if (!(await ensureFresh())) return null;
  const first = await send();
  if (first.status !== 403) return first;
  if (!(await ensureFresh(true))) return first;
  return send();
}
