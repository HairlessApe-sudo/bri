'use client';

import {type FormEvent, useEffect, useRef, useState} from 'react';
import {consumeInviteFragment, createInviteSubmission} from '../lib/customer-invite-client.mjs';

type Phase = 'preparing' | 'unavailable' | 'invalid' | 'ready' | 'submitting' | 'acknowledged' | 'unconfirmed';

export function CustomerInviteSetup({enabled = false}: {enabled?: boolean}) {
  const [phase, setPhase] = useState<Phase>(enabled ? 'preparing' : 'unavailable');
  const [error, setError] = useState('');
  const initialized = useRef(false);
  const generation = useRef(0);
  const inFlight = useRef(false);
  const submitter = useRef<ReturnType<typeof createInviteSubmission> | null>(null);

  useEffect(() => {
    if (!enabled) {
      consumeInviteFragment(window.location, window.history);
      submitter.current = null;
      setPhase('unavailable');
    } else if (!initialized.current) {
      initialized.current = true;
      const proof = consumeInviteFragment(window.location, window.history);
      if (proof) {
        submitter.current = createInviteSubmission(proof);
        setPhase('ready');
      } else setPhase('invalid');
    }
    const retire = () => {
      generation.current++;
      consumeInviteFragment(window.location, window.history);
      submitter.current = null;
      inFlight.current = true;
      setPhase(enabled ? 'invalid' : 'unavailable');
    };
    const restore = (event: PageTransitionEvent) => { if (event.persisted) retire(); };
    window.addEventListener('hashchange', retire);
    window.addEventListener('popstate', retire);
    window.addEventListener('pageshow', restore);
    return () => {
      generation.current++;
      window.removeEventListener('hashchange', retire);
      window.removeEventListener('popstate', retire);
      window.removeEventListener('pageshow', restore);
    };
  }, [enabled]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (phase !== 'ready' || inFlight.current || !submitter.current) return;
    inFlight.current = true;
    const form = event.currentTarget;
    const values = new FormData(form);
    const password = String(values.get('initial-password') ?? '');
    const confirmation = String(values.get('initial-password-confirmation') ?? '');
    form.reset();
    values.delete('initial-password');
    values.delete('initial-password-confirmation');
    setError('');
    setPhase('submitting');
    const currentGeneration = generation.current;
    const result = await submitter.current.submit(password, confirmation);
    if (generation.current !== currentGeneration) return;
    if (result.outcome === 'invalid-password') {
      inFlight.current = false;
      setPhase('ready');
      setError('Use at least 24 characters and enter the same initial password twice. No request was sent.');
      return;
    }
    submitter.current = null;
    setPhase(result.outcome === 'provider-acknowledged' ? 'acknowledged' : 'unconfirmed');
  }

  if (phase === 'unavailable') return <p role="status">Initial invitation setup is unavailable. The Owner must complete qualification and authorize these exact customer invitations before enabling setup.</p>;
  if (phase === 'preparing') return <p role="status">Preparing private invitation setup…</p>;
  if (phase === 'invalid') return <>
    <p className="auth-error" role="alert">Invitation unavailable or invalid. Open the original authorized invitation in this browser. Do not paste the link into support chat.</p>
    <a href="/login" referrerPolicy="no-referrer">Ordinary sign in</a>
  </>;
  if (phase === 'acknowledged') return <>
    <p className="auth-notice" role="status">The provider acknowledged initial password setup and local invitation-session sign-out. This has not enrolled MFA or activated customer access.</p>
    <p>Sign in afresh with your email and password, then complete the ordinary TOTP setup or challenge. Native customer onboarding and explicit access grants remain separate.</p>
    <a href="/login" referrerPolicy="no-referrer">Continue to ordinary sign in</a>
  </>;
  if (phase === 'unconfirmed') return <>
    <p className="auth-error" role="alert">Setup could not be confirmed. The invitation may have been consumed or the password may already have changed. Do not retry this setup or request another invitation automatically. Ask the authorized Owner to reconcile the exact account privately.</p>
    <a href="/login" referrerPolicy="no-referrer">Ordinary sign in</a>
  </>;
  return <form className="auth-form" onSubmit={submit}>
    <p>Choose your own initial password of at least 24 characters. This single-use invitation cannot be used for ordinary password recovery.</p>
    <label>Initial password<input name="initial-password" type="password" autoComplete="new-password" minLength={24} maxLength={1024} required disabled={phase === 'submitting'} /></label>
    <label>Confirm initial password<input name="initial-password-confirmation" type="password" autoComplete="new-password" minLength={24} maxLength={1024} required disabled={phase === 'submitting'} /></label>
    {error && <p className="auth-error" role="alert">{error}</p>}
    <button className="auth-submit" type="submit" disabled={phase === 'submitting'}>{phase === 'submitting' ? 'Confirming one-time invitation…' : 'Confirm invitation and set initial password'}</button>
    <p className="auth-help">Use a private browser without recording. Never share passwords, invitation links or authenticator codes. No workspace session is created here.</p>
  </form>;
}
