'use client';

import { useCallback, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { createClient } from '@supabase/supabase-js';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';
import { Turnstile } from '@/components/turnstile';
import { captchaSiteKey } from '@/lib/login-throttle.mjs';
import { PASSWORD_RULE, passwordAcceptable } from '@/lib/customer-onboarding-client.mjs';
import { passwordChangeError, validateProfile } from '@/lib/account-profile.mjs';

type Identity = { email: string | null; emailConfirmed: boolean; firstName: string; lastName: string; authenticatorConfigured: boolean };
type Notice = { tone: 'success' | 'error'; text: string } | null;

function NoticeLine({ notice }: { notice: Notice }) {
  if (!notice) return null;
  return <p className={`account-notice ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p>;
}

/** Shared by BRS Platform Administration and customer workspaces; the surrounding shell supplies the theme. */
export function AccountSettings({ identity }: { identity: Identity }) {
  return <div className="account-sections">
    <ProfileSection identity={identity} />
    <SecuritySection identity={identity} />
  </div>;
}

function ProfileSection({ identity }: { identity: Identity }) {
  const router = useRouter();
  const [firstName, setFirstName] = useState(identity.firstName);
  const [lastName, setLastName] = useState(identity.lastName);
  const [saved, setSaved] = useState({ firstName: identity.firstName, lastName: identity.lastName });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const changed = firstName.trim() !== saved.firstName || lastName.trim() !== saved.lastName;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const checked = validateProfile({ firstName, lastName });
    if (!checked.value) { setNotice({ tone: 'error', text: checked.error! }); return; }
    setBusy(true); setNotice(null);
    try {
      // The account's own profile data: the user's own session, no privileged credential.
      const { data, error } = await createSupabaseBrowserClient().auth.updateUser({ data: checked.value });
      if (error || data.user?.user_metadata?.first_name !== checked.value.first_name || data.user?.user_metadata?.last_name !== checked.value.last_name)
        throw new Error('not saved');
      const next = { firstName: checked.value.first_name, lastName: checked.value.last_name };
      setFirstName(next.firstName); setLastName(next.lastName); setSaved(next);
      setNotice({ tone: 'success', text: 'Your name has been saved.' });
      router.refresh();
    } catch {
      setNotice({ tone: 'error', text: 'Your name could not be saved. Nothing was changed; try again.' });
    } finally { setBusy(false); }
  }

  return <section className="content-panel account-panel" aria-labelledby="profile-title">
    <p className="section-kicker">PERSONAL INFORMATION</p>
    <h2 id="profile-title">Your details</h2>
    <form className="account-form" onSubmit={save} noValidate>
      <div className="account-field-row">
        <label>First name<input name="firstName" autoComplete="given-name" maxLength={80} value={firstName} onChange={e => { setFirstName(e.target.value); setNotice(null); }} required /></label>
        <label>Last name<input name="lastName" autoComplete="family-name" maxLength={80} value={lastName} onChange={e => { setLastName(e.target.value); setNotice(null); }} required /></label>
      </div>
      <dl className="account-facts">
        <div><dt>Email address</dt><dd>{identity.email ?? 'Not available'}</dd></div>
        <div><dt>Email confirmation</dt><dd><span className={`account-pill ${identity.emailConfirmed ? 'positive' : 'warning'}`}>{identity.emailConfirmed ? 'Confirmed' : 'Not confirmed'}</span></dd></div>
      </dl>
      <p className="field-hint">To change your email address, contact Black Raven Studios support.</p>
      <NoticeLine notice={notice} />
      <div className="account-actions"><button className="account-button" type="submit" disabled={busy || !changed}>{busy ? 'Saving…' : 'Save changes'}</button></div>
    </form>
  </section>;
}

function SecuritySection({ identity }: { identity: Identity }) {
  const router = useRouter();
  const siteKey = captchaSiteKey(process.env.NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY);
  const [current, setCurrent] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [captchaToken, setCaptchaToken] = useState('');
  const [captchaReset, setCaptchaReset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const onToken = useCallback((token: string) => setCaptchaToken(token), []);
  const clearNotice = () => setNotice(null);
  const fieldsReady = useMemo(() => current && code && password && repeat, [current, code, password, repeat]);

  async function change(event: React.FormEvent) {
    event.preventDefault();
    if (!identity.email) { setNotice({ tone: 'error', text: 'Your password cannot be changed here. Contact Black Raven Studios support.' }); return; }
    if (!passwordAcceptable(password)) { setNotice({ tone: 'error', text: `New password: ${PASSWORD_RULE}` }); return; }
    if (password !== repeat) { setNotice({ tone: 'error', text: 'The new password and its confirmation are not the same.' }); return; }
    if (password === current) { setNotice({ tone: 'error', text: 'Your new password must be different from your current password.' }); return; }
    if (!/^\d{6}$/.test(code.trim())) { setNotice({ tone: 'error', text: 'Enter the 6-digit code from your authenticator app.' }); return; }
    if (siteKey && !captchaToken) { setNotice({ tone: 'error', text: 'The security check has not completed yet. Wait a moment and try again.' }); return; }
    setBusy(true); setNotice(null);
    const auth = createSupabaseBrowserClient().auth;
    try {
      // 1. Current password, checked in a separate throw-away session that is ended immediately.
      //    The signed-in session is not touched.
      const verifier = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {
        auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false, storageKey: `bri-verify-${crypto.randomUUID()}` } });
      const proof = await verifier.auth.signInWithPassword({ email: identity.email, password: current, ...(siteKey ? { options: { captchaToken } } : {}) });
      if (proof.data.session) await verifier.auth.signOut({ scope: 'local' }).catch(() => undefined);
      if (proof.error || !proof.data.session) throw proof.error ?? { code: 'invalid_credentials' };
      // 2. A fresh authenticator code on the signed-in session.
      const { data: factors, error: factorError } = await auth.mfa.listFactors();
      const factor = factors?.totp?.find(item => item.status === 'verified');
      if (factorError || !factor) throw factorError ?? { code: 'insufficient_aal' };
      const challenge = await auth.mfa.challenge({ factorId: factor.id });
      if (challenge.error || !challenge.data?.id) throw challenge.error ?? {};
      const verified = await auth.mfa.verify({ factorId: factor.id, challengeId: challenge.data.id, code: code.trim() });
      if (verified.error) throw verified.error;
      // 3. The new password, on the user's own verified session (current password included where required).
      const updated = await auth.updateUser({ password, current_password: current });
      if (updated.error) throw updated.error;
    } catch (error) {
      setNotice({ tone: 'error', text: passwordChangeError(error) });
      setCaptchaReset(value => value + 1);
      setBusy(false);
      return;
    }
    // The password is changed. Other sessions end; if the provider also ended this one, continue by signing
    // in again rather than leaving a broken session behind (the onboarding lesson).
    setCurrent(''); setCode(''); setPassword(''); setRepeat('');
    const still = await auth.getUser().catch(() => null);
    if (!still || still.error || !still.data.user) {
      await auth.signOut({ scope: 'local' }).catch(() => undefined);
      window.location.assign('/login?reason=password-updated');
      return;
    }
    setNotice({ tone: 'success', text: 'Your password has been changed. Other devices have been signed out.' });
    setCaptchaReset(value => value + 1);
    setBusy(false);
    router.refresh();
  }

  return <section className="content-panel account-panel" aria-labelledby="security-title">
    <p className="section-kicker">ACCOUNT SECURITY</p>
    <h2 id="security-title">Sign-in and security</h2>
    <dl className="account-facts">
      <div><dt>Authenticator app</dt><dd><span className={`account-pill ${identity.authenticatorConfigured ? 'positive' : 'warning'}`}>{identity.authenticatorConfigured ? 'Set up' : 'Not set up'}</span></dd></div>
    </dl>
    <p className="field-hint">If you lose access to your authenticator app, contact Black Raven Studios support.</p>
    {identity.authenticatorConfigured ? <form className="account-form" onSubmit={change} noValidate>
      <h3>Change password</h3>
      <label>Current password<input type="password" name="currentPassword" autoComplete="current-password" maxLength={128} value={current} onChange={e => { setCurrent(e.target.value); clearNotice(); }} /></label>
      <div className="account-field-row">
        <label>New password<input type="password" name="newPassword" autoComplete="new-password" maxLength={128} value={password} onChange={e => { setPassword(e.target.value); clearNotice(); }} /></label>
        <label>Confirm new password<input type="password" name="confirmPassword" autoComplete="new-password" maxLength={128} value={repeat} onChange={e => { setRepeat(e.target.value); clearNotice(); }} /></label>
      </div>
      <p className="field-hint">{PASSWORD_RULE}</p>
      <label className="account-code">Authenticator code<input name="authenticatorCode" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => { setCode(e.target.value.replace(/\D/g, '')); clearNotice(); }} /></label>
      {siteKey && <Turnstile siteKey={siteKey} onToken={onToken} resetSignal={captchaReset} />}
      <NoticeLine notice={notice} />
      <div className="account-actions"><button className="account-button" type="submit" disabled={busy || !fieldsReady}>{busy ? 'Changing…' : 'Change password'}</button></div>
    </form> : <p>Set up your authenticator app when you next sign in before changing your password.</p>}
  </section>;
}
