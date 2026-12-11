'use client';

import { useActionState, useCallback, useEffect, useState } from 'react';
import { submitDemoRequest } from '@/app/request-demo/actions';
import { Turnstile } from '@/components/turnstile';
import { DEMO_INTERESTS, type DemoRequestState } from '@/lib/demo-request.mjs';
import { captchaSiteKey } from '@/lib/login-throttle.mjs';
import { BRS, EXTERNAL_LINK } from '@/lib/site.mjs';

const initial: DemoRequestState = { status: 'idle' };

export function DemoRequestForm() {
  const [state, action, pending] = useActionState(submitDemoRequest, initial);
  const [startedAt] = useState(() => String(Date.now()));
  const [token, setToken] = useState('');
  const onToken = useCallback((value: string) => setToken(value), []);
  const [captchaReset, setCaptchaReset] = useState(0);
  // Turnstile tokens are single-use: every answer from the server needs a fresh one.
  useEffect(() => { if (state.status !== 'idle') setCaptchaReset(value => value + 1); }, [state]);
  const siteKey = captchaSiteKey(process.env.NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY);
  const errors = state.status === 'invalid' ? state.errors : {};
  const field = (name: string) => ({ 'aria-invalid': errors[name] ? true : undefined, 'aria-describedby': errors[name] ? `${name}-error` : undefined });
  const error = (name: string) => errors[name] ? <span className="field-error" id={`${name}-error`}>{errors[name]}</span> : null;

  if (state.status === 'sent') return <div className="demo-result demo-success" role="status" tabIndex={-1}>
    <strong>Thank you — your request has been sent.</strong>
    <p>Black Raven Studios will reply to the email address you provided to arrange a demonstration. You have not been subscribed to anything.</p>
  </div>;

  return <form className="demo-form" action={action} noValidate>
    <div className="demo-grid">
      <label>Full name<input name="fullName" autoComplete="name" required maxLength={120} {...field('fullName')} />{error('fullName')}</label>
      <label>Organisation<input name="organisation" autoComplete="organization" required maxLength={160} {...field('organisation')} />{error('organisation')}</label>
      <label>Job title<input name="jobTitle" autoComplete="organization-title" required maxLength={120} {...field('jobTitle')} />{error('jobTitle')}</label>
      <label>Business email<input name="email" type="email" autoComplete="email" required maxLength={254} {...field('email')} />{error('email')}</label>
      <label>Phone <span className="optional">(optional)</span><input name="phone" type="tel" autoComplete="tel" maxLength={30} {...field('phone')} />{error('phone')}</label>
    </div>
    <fieldset className="demo-interests" {...field('interests')}>
      <legend>Areas of interest</legend>
      {DEMO_INTERESTS.map(([value, label]) => <label key={value} className="check"><input type="checkbox" name="interests" value={value} />{label}</label>)}
      {error('interests')}
    </fieldset>
    <label className="demo-message">Additional information <span className="optional">(optional)</span><textarea name="message" rows={5} maxLength={2000} {...field('message')} />{error('message')}</label>
    <div className="honeypot" aria-hidden="true"><label>Website<input name="website" tabIndex={-1} autoComplete="off" /></label></div>
    <input type="hidden" name="startedAt" value={startedAt} />
    <label className="check privacy-check"><input type="checkbox" name="privacy" value="accepted" required {...field('privacy')} />
      <span>I have read the <a href={BRS.privacyUrl} {...EXTERNAL_LINK}>Black Raven Studios privacy statement</a>. My details are used only to respond to this request; they are not stored by BRI and I will not be subscribed to marketing.</span></label>
    {error('privacy')}
    {siteKey && <Turnstile siteKey={siteKey} onToken={onToken} resetSignal={captchaReset} action="demo_request" />}
    {siteKey && <input type="hidden" name="cf-turnstile-response" value={token} />}
    {state.status !== 'idle' && <p className={state.status === 'unavailable' ? 'demo-result demo-notice' : 'demo-result demo-error'} role="alert">{state.message}</p>}
    <button className="btn btn-primary" type="submit" disabled={pending || Boolean(siteKey && !token)}>{pending ? 'Sending…' : 'Request a demo'}</button>
  </form>;
}
