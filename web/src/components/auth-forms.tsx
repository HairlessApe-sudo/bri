'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { type FormEvent, useEffect, useState } from 'react';
import { authNotice, briAuthFailureReason, completeBriAuth, providerFailureReason, SafeAuthError, verifyTotpChallenge } from '@/lib/auth-flow.mjs';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

async function startBriSession() {
  const response = await fetch('/api/bri/v1/auth/session', {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (!response.ok) throw new SafeAuthError(briAuthFailureReason(response));
}

async function routeAfterAuth(router: ReturnType<typeof useRouter>) {
  const supabase = createSupabaseBrowserClient();
  const { data: assurance, error: assuranceError } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
  if (assuranceError) throw new SafeAuthError(providerFailureReason(assuranceError, 'mfa'));
  const { data: factorData, error: factorError } = await supabase.auth.mfa.listFactors();
  if (factorError) throw new SafeAuthError(providerFailureReason(factorError, 'mfa'));
  const hasVerifiedTotp = Boolean(factorData?.totp?.some((factor) => factor.status === 'verified'));
  const destination = await completeBriAuth({
    currentLevel: assurance?.currentLevel ?? null,
    nextLevel: assurance?.nextLevel ?? null,
    hasVerifiedTotp,
    startSession: startBriSession,
  });
  router.replace(destination);
  router.refresh();
}

function FormFeedback({ error, notice }: { error: string; notice: string }) {
  return <>
    {error && <p className="auth-error" role="alert">{error}</p>}
    {notice && <p className="auth-notice" role="status">{notice}</p>}
  </>;
}

export function LoginForm({ notice = '' }: { notice?: string }) {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const { error: signInError } = await createSupabaseBrowserClient().auth.signInWithPassword({ email: email.trim(), password });
      if (signInError) throw new SafeAuthError(providerFailureReason(signInError, 'password'));
      await routeAfterAuth(router);
    } catch (caught) {
      setError(caught instanceof SafeAuthError ? caught.message : authNotice('auth-unavailable'));
      setBusy(false);
    }
  }

  return <>
    <form className="auth-form" onSubmit={submit}>
      <label>Email<input type="email" name="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
      <label>Password<input type="password" name="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
      <FormFeedback error={error} notice={notice} />
      <button className="auth-submit" type="submit" disabled={busy}>{busy ? 'Verifying…' : 'Continue securely'}</button>
    </form>
    <div className="auth-links"><Link href="/auth/recover">Forgot your password?</Link><span>Account access is provisioned by BRI; public sign-up is disabled.</span></div>
  </>;
}

export function TotpChallengeForm() {
  const router = useRouter();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    async function checkFactors() {
      try {
        const { data, error: factorError } = await createSupabaseBrowserClient().auth.mfa.listFactors();
        if (factorError) throw new SafeAuthError(providerFailureReason(factorError, 'mfa'));
        if (!data?.totp?.some((factor) => factor.status === 'verified') && !cancelled) {
          router.replace('/auth/mfa/enroll');
        }
      } catch (caught) {
        if (!cancelled) setError(caught instanceof SafeAuthError ? caught.message : authNotice('auth-unavailable'));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void checkFactors();
    return () => { cancelled = true; };
  }, [router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const supabase = createSupabaseBrowserClient();
      const destination = await verifyTotpChallenge(supabase.auth.mfa, code);
      if (destination) router.replace(destination);
      else await routeAfterAuth(router);
    } catch (caught) {
      setError(caught instanceof SafeAuthError ? caught.message : authNotice('auth-unavailable'));
      setBusy(false);
    }
  }

  return <>
    <form className="auth-form" onSubmit={submit}>
      <label>Authenticator code<input type="text" name="totp" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label>
      <FormFeedback error={error} notice="" />
      <button className="auth-submit" type="submit" disabled={busy || loading}>{busy ? 'Checking code…' : loading ? 'Checking authenticator…' : 'Verify and continue'}</button>
    </form>
    <p className="auth-help">If you have lost access to your authenticator, contact authorized BRI support. Self-service factor removal is disabled.</p>
  </>;
}

export function TotpEnrollmentForm() {
  const router = useRouter();
  const [factor, setFactor] = useState<{ id: string; qrCode: string; secret: string } | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function beginEnrollment() {
    setBusy(true);
    setError('');
    try {
      const supabase = createSupabaseBrowserClient();
      const { data: existing, error: listError } = await supabase.auth.mfa.listFactors();
      if (listError) throw new SafeAuthError(providerFailureReason(listError, 'mfa'));
      const verified = existing?.totp?.find((item) => item.status === 'verified');
      if (verified) {
        router.replace('/auth/mfa/challenge');
        return;
      }
      for (const pending of existing?.all?.filter((item) => item.factor_type === 'totp' && item.status === 'unverified') ?? []) {
        const { error: removeError } = await supabase.auth.mfa.unenroll({ factorId: pending.id });
        if (removeError) throw new SafeAuthError(providerFailureReason(removeError, 'mfa'));
      }
      const { data, error: enrollError } = await supabase.auth.mfa.enroll({ factorType: 'totp', friendlyName: 'BRI authenticator' });
      if (enrollError || !data?.totp) throw new SafeAuthError(providerFailureReason(enrollError, 'mfa'));
      setFactor({ id: data.id, qrCode: data.totp.qr_code, secret: data.totp.secret });
    } catch (caught) {
      setError(caught instanceof SafeAuthError ? caught.message : authNotice('auth-unavailable'));
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!factor) return;
    setBusy(true);
    setError('');
    try {
      const supabase = createSupabaseBrowserClient();
      const { data: challenge, error: challengeError } = await supabase.auth.mfa.challenge({ factorId: factor.id });
      if (challengeError || !challenge) throw new SafeAuthError(providerFailureReason(challengeError, 'mfa'));
      const { error: verifyError } = await supabase.auth.mfa.verify({ factorId: factor.id, challengeId: challenge.id, code: code.trim() });
      if (verifyError) throw new SafeAuthError(providerFailureReason(verifyError, 'mfa'));
      await routeAfterAuth(router);
    } catch (caught) {
      setError(caught instanceof SafeAuthError ? caught.message : authNotice('auth-unavailable'));
      setBusy(false);
    }
  }

  return <>
    {factor ? <div className="totp-setup">
      <p>Scan this QR code with an authenticator app. The setup key is shown for manual entry if needed.</p>
      <img className="totp-qr" src={factor.qrCode} alt="TOTP enrollment QR code" referrerPolicy="no-referrer" />
      <p className="totp-secret-label">Manual setup key</p><code className="totp-secret">{factor.secret}</code>
      <form className="auth-form" onSubmit={submit}>
        <label>Enter the six-digit code from your app<input type="text" name="totp" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label>
        <FormFeedback error={error} notice="" />
        <button className="auth-submit" type="submit" disabled={busy}>{busy ? 'Verifying setup…' : 'Verify authenticator'}</button>
      </form>
    </div> : <>
      <FormFeedback error={error} notice={error ? '' : 'An authenticator must be registered and verified before workspace access.'} />
      <button className="auth-submit" type="button" onClick={beginEnrollment} disabled={busy}>{busy ? 'Preparing setup…' : 'Set up TOTP authenticator'}</button>
    </>}
    <p className="auth-help">BRI will not allow protected access until this TOTP factor is verified. For lost-device recovery, contact authorized BRI support.</p>
  </>;
}
