'use client';

import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import './customer-administration.css';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { StatusPill } from '@/components/customer-administration-views';
import {
  COMMUNICATION, MAX_ADMINISTRATORS, OnboardingInputError, PLATFORM_FRESHNESS_SECONDS, SETUP_LABELS, STAGES, onboardingOutcomes,
  parseAdministratorRows, type AdministratorAccountRow, type AdministratorPayload, type AdministratorRow,
  type OnboardingOutcome, type ProvisionedAdministrator,
} from '@/lib/customer-onboarding-client.mjs';

type Reply = { outcome?: OnboardingOutcome; detail?: string; field?: string; message?: string; receipt?: unknown };

async function send(url: string, method: 'GET' | 'POST', body?: unknown): Promise<{ status: number; reply: Reply | null }> {
  const response = await fetch(url, {
    method, credentials: 'same-origin', cache: 'no-store',
    ...(body === undefined ? {} : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  });
  let reply: Reply | null = null;
  try { reply = await response.json(); } catch { reply = null; }
  return { status: response.status, reply };
}

function outcomeText(reply: Reply | null): string {
  const outcome = reply?.outcome && Object.hasOwn(onboardingOutcomes, reply.outcome) ? reply.outcome : 'unavailable';
  return reply?.message ?? onboardingOutcomes[outcome];
}

function TemporaryPassword({ value }: { value: string }) {
  const [shown, setShown] = useState(false);
  const [copied, setCopied] = useState(false);
  return <span className="temporary-password">
    <span className="mono" aria-label={shown ? 'Temporary password' : 'Temporary password hidden'}>{shown ? value : '••••••••••••••••••••'}</span>
    <button className="admin-button secondary small" type="button" onClick={() => setShown(v => !v)}>{shown ? 'Hide' : 'Show'}</button>
    <button className="admin-button secondary small" type="button" onClick={() => { void navigator.clipboard?.writeText(value).then(() => setCopied(true)); }}>{copied ? 'Copied' : 'Copy'}</button>
  </span>;
}

const blank = (method: AdministratorRow['method']): AdministratorRow => ({ email: '', firstName: '', lastName: '', method });

// Dynamic administrator preparation: name and email only; BRI creates or finds the sign-in account.
export function AdministratorProvisioningForm({ customer, existingCount, invitations, enabled }: {
  customer: { name: string; tenantId: string }; existingCount: number; invitations: boolean; enabled: boolean;
}) {
  const router = useRouter();
  const defaultMethod: AdministratorRow['method'] = invitations ? 'invitation' : 'temporary_password';
  const minimum = existingCount === 0 ? 2 : 1;
  const [rows, setRows] = useState<AdministratorRow[]>(() => Array.from({ length: minimum }, () => blank(defaultMethod)));
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  const [review, setReview] = useState<AdministratorPayload | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<ProvisionedAdministrator[] | null>(null);
  const [sending, setSending] = useState<Record<string, 'sending' | 'sent' | 'failed'>>({});
  const { ensureFresh, prompt } = useAuthenticatorStepUp(PLATFORM_FRESHNESS_SECONDS);

  const update = (index: number, key: keyof AdministratorRow, value: string) => {
    setRows(previous => previous.map((row, i) => i === index ? { ...row, [key]: value } : row));
    setFieldError(null); setReview(null); setError(null);
  };
  function check(event: FormEvent) {
    event.preventDefault();
    try { setReview(parseAdministratorRows(rows, { existingCount, invitations })); setFieldError(null); }
    catch (failure) { setFieldError({ field: (failure as OnboardingInputError).field, message: (failure as Error).message }); }
  }
  async function confirm() {
    if (!review || pending) return;
    setPending(true); setError(null);
    try {
      const sent = await withStepUp(ensureFresh, () => send(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/administrators`, 'POST', review));
      if (!sent) return;
      const receipt = sent.status === 201 && sent.reply?.outcome === 'prepared' ? sent.reply.receipt as ProvisionedAdministrator[] : null;
      if (receipt) {
        setDone(receipt); setReview(null); setRows(Array.from({ length: 1 }, () => blank(defaultMethod)));
        // Email onboarding: send each administrator's instructions right away (the authenticator check is fresh).
        for (const admin of receipt.filter(a => a.setup === 'onboarding_email')) {
          setSending(previous => ({ ...previous, [admin.principalId]: 'sending' }));
          let ok = false;
          try {
            const result = await send(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/administrators/${admin.principalId}/onboarding`, 'POST');
            ok = result.status === 200 && result.reply?.outcome === 'sent';
          } catch { ok = false; }
          setSending(previous => ({ ...previous, [admin.principalId]: ok ? 'sent' : 'failed' }));
        }
        router.refresh();
      }
      else setError(outcomeText(sent.reply));
    } catch { setError(onboardingOutcomes.unavailable); }
    finally { setPending(false); }
  }
  const err = (index: number, key: string) => fieldError?.field === `${index}.${key}` ? fieldError.message : undefined;

  if (done) return <div className="outcome-panel outcome-success" role="status">
    <p><strong>Administrators prepared.</strong> {onboardingOutcomes.prepared}</p>
    <table className="admin-table"><thead><tr><th>Administrator</th><th>Account setup</th><th>Temporary password</th></tr></thead><tbody>
      {done.map(a => <tr key={a.principalId}><td><strong>{a.name}</strong><br /><span className="muted">{a.email}</span></td>
        <td>{SETUP_LABELS[a.setup]}{a.setup === 'onboarding_email' && <><br /><span className={sending[a.principalId] === 'failed' ? 'field-error' : 'muted'} role="status">
          {sending[a.principalId] === 'sent' ? 'Accepted by mail server' : sending[a.principalId] === 'failed' ? 'Not sent — use “Send onboarding instructions” in the administrator list' : 'Sending…'}</span></>}</td>
        <td>{a.temporaryPassword ? <TemporaryPassword value={a.temporaryPassword} /> : '—'}</td></tr>)}
    </tbody></table>
    <p className="field-hint">Each administrator chooses their own password, sets up an authenticator app and confirms their administrator access. Onboarding emails contain a single-use setup link and never a password. Temporary passwords are not stored by BRI and cannot be shown again; issue a new one from the administrator list if needed.</p>
    <div className="admin-form-actions"><button className="admin-button" type="button" disabled={Object.values(sending).includes('sending')} onClick={() => { setDone(null); setSending({}); }}>Done</button></div>
  </div>;

  return <>
    {!enabled && <div className="integration-note" role="note"><p><strong>Not available yet.</strong> {onboardingOutcomes['not-enabled']}</p></div>}
    <form className="admin-form" onSubmit={check} noValidate aria-busy={pending}>
      {rows.map((row, index) => <fieldset key={index} disabled={pending || !enabled}>
        <legend>Administrator {existingCount + index + 1}</legend>
        <div className="field-row">
          <label className="admin-field" htmlFor={`adm-${index}-first`}>First name
            <input id={`adm-${index}-first`} value={row.firstName} maxLength={80} autoComplete="off" onChange={e => update(index, 'firstName', e.target.value)} aria-invalid={err(index, 'firstName') ? true : undefined} />
            {err(index, 'firstName') && <span className="field-error" role="alert">{err(index, 'firstName')}</span>}</label>
          <label className="admin-field" htmlFor={`adm-${index}-last`}>Last name
            <input id={`adm-${index}-last`} value={row.lastName} maxLength={80} autoComplete="off" onChange={e => update(index, 'lastName', e.target.value)} aria-invalid={err(index, 'lastName') ? true : undefined} />
            {err(index, 'lastName') && <span className="field-error" role="alert">{err(index, 'lastName')}</span>}</label>
        </div>
        <label className="admin-field" htmlFor={`adm-${index}-email`}>Email address
          <input id={`adm-${index}-email`} type="email" value={row.email} maxLength={254} autoComplete="off" onChange={e => update(index, 'email', e.target.value)} aria-invalid={err(index, 'email') ? true : undefined} />
          {err(index, 'email') && <span className="field-error" role="alert">{err(index, 'email')}</span>}</label>
        <div className="admin-field" role="radiogroup" aria-label={`Account setup for administrator ${existingCount + index + 1}`}>Account setup
          <label className="radio-option"><input type="radio" name={`adm-${index}-method`} value="invitation" checked={row.method === 'invitation'} disabled={!invitations}
            onChange={() => update(index, 'method', 'invitation')} /> Email onboarding instructions{!invitations && ' (not available yet)'}</label>
          <label className="radio-option"><input type="radio" name={`adm-${index}-method`} value="temporary_password" checked={row.method === 'temporary_password'}
            onChange={() => update(index, 'method', 'temporary_password')} /> Temporary password</label>
          {err(index, 'method') && <span className="field-error" role="alert">{err(index, 'method')}</span>}
        </div>
        {rows.length > minimum && <button className="admin-button secondary small" type="button" onClick={() => { setRows(r => r.filter((_, i) => i !== index)); setReview(null); setFieldError(null); }}>Remove</button>}
      </fieldset>)}
      {fieldError && !fieldError.field && <p className="field-error" role="alert">{fieldError.message}</p>}
      <p className="field-hint">At least two eligible administrators are needed before activation; you can prepare more. Accounts may belong to the same person, but not to your own platform account. An existing account with the same email is used as it is: its password is never changed.</p>
      <div className="admin-form-actions">
        <button className="admin-button secondary" type="button" disabled={!enabled || pending || rows.length + existingCount >= MAX_ADMINISTRATORS}
          onClick={() => { setRows(r => [...r, blank(defaultMethod)]); setReview(null); }}>Add administrator</button>
        <button className="admin-button" type="submit" disabled={!enabled || pending}>Review changes</button>
      </div>
    </form>
    {review && enabled && <div className="confirm-panel" role="alertdialog" aria-modal="false" aria-labelledby="review-admins-title">
      <h3 id="review-admins-title">Prepare {review.administrators.length} administrator{review.administrators.length === 1 ? '' : 's'} for {customer.name}?</h3>
      <ul>{review.administrators.map(a => <li key={a.email}><strong>{a.first_name} {a.last_name}</strong> · {a.email} · {a.method === 'invitation' ? 'onboarding instructions by email' : 'temporary password'}</li>)}</ul>
      <p>New accounts are created for these addresses. Each becomes a pending administrator and gains access only after choosing a password, setting up an authenticator and confirming. {review.administrators.some(a => a.method === 'invitation') ? 'Onboarding emails are sent as soon as you confirm. ' : ''}This is recorded in the audit history.</p>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void confirm()} disabled={pending} autoFocus>{pending ? 'Preparing…' : 'Confirm changes'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setReview(null)} disabled={pending}>Back to editing</button>
      </div>
    </div>}
    {prompt}
    {error && <div className="outcome-panel outcome-error" role="alert"><p><strong>Not prepared.</strong> {error}</p></div>}
  </>;
}

function when(value: string | null) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

// Administrators of one customer with their setup progress and onboarding emails; send / resend instructions,
// new temporary password (manual fallback).
type MailCheckResult = { ok: boolean; stage: string | null; code: string | null; responseCode: number | null; detail?: string;
  stages: { stage: string; ok: boolean; ms: number; note?: string }[] };
const STAGE_LABELS: Record<string, string> = { configuration: 'Mail settings', dns: 'Find mail server', tcp: 'Connect', tls: 'Secure connection (TLS)',
  greeting: 'Mail server ready', authentication: 'Sign in to mailbox', submission: 'Test email accepted' };

// Checks the BRS mail server stage by stage and sends one test email to the BRI support mailbox.
function MailCheck() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<MailCheckResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true); setError(null); setResult(null);
    try {
      const { status, reply } = await send('/api/platform/mail-check', 'POST');
      const check = (reply as { check?: MailCheckResult } | null)?.check;
      if (status === 200 && check) setResult(check); else setError(outcomeText(reply));
    } catch { setError(onboardingOutcomes.unavailable); }
    finally { setBusy(false); }
  }
  return <div className="mail-check">
    <button className="admin-button secondary small" type="button" disabled={busy} onClick={() => void run()}>{busy ? 'Checking…' : 'Check email delivery'}</button>
    <span className="field-hint"> Sends one test email to the BRI support mailbox and reports each step.</span>
    {error && <p className="field-error" role="alert">{error}</p>}
    {result && <div role="status">
      <ul className="mail-check-stages">{result.stages.map(s => <li key={s.stage} className={s.ok ? 'ok' : 'fail'}>
        {s.ok ? '✓' : '✗'} {STAGE_LABELS[s.stage] ?? s.stage}{s.note ? ` (${s.note})` : ''}</li>)}
        {!result.ok && result.stage === 'configuration' && <li className="fail">✗ Mail settings incomplete: {result.detail}</li>}</ul>
      <p className={result.ok ? 'field-hint' : 'field-error'}>{result.ok
        ? 'The BRS mail server accepted the test email. Check that it arrived in the support mailbox (and not in spam).'
        : `Stopped at: ${STAGE_LABELS[result.stage ?? ''] ?? result.stage}${result.code ? ` (${result.code}${result.responseCode ? ` ${result.responseCode}` : ''})` : ''}.`}</p>
    </div>}
  </div>;
}

export function AdministratorAccountsPanel({ tenantId, invitations, enabled, activated }: { tenantId: string; invitations: boolean; enabled: boolean; activated: boolean }) {
  const [rows, setRows] = useState<AdministratorAccountRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ principalId: string; text: string; password?: string; error?: boolean } | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp(PLATFORM_FRESHNESS_SECONDS);
  const base = `/api/platform/customers/${encodeURIComponent(tenantId)}/administrators`;
  const load = useCallback(async () => {
    try {
      const { status, reply } = await send(base, 'GET');
      if (status === 200 && Array.isArray(reply?.receipt)) { setRows(reply.receipt as AdministratorAccountRow[]); setFailed(false); }
      else setFailed(true);
    } catch { setFailed(true); }
  }, [base]);
  useEffect(() => { if (enabled) void load(); }, [enabled, load]);

  async function act(row: AdministratorAccountRow, operation: 'onboarding' | 'temporary-password') {
    setBusy(`${row.principalId}:${operation}`); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => send(`${base}/${row.principalId}/${operation}`, 'POST'));
      if (!sent) return;
      const ok = sent.status === 200 && (sent.reply?.outcome === 'sent' || sent.reply?.outcome === 'reissued');
      if (operation === 'onboarding') void load();
      const password = (sent.reply?.receipt as { temporaryPassword?: string } | undefined)?.temporaryPassword;
      setNotice({ principalId: row.principalId, text: ok ? onboardingOutcomes[sent.reply!.outcome!] : outcomeText(sent.reply), password: ok ? password : undefined, error: !ok });
      if (ok) void load();
    } catch { setNotice({ principalId: row.principalId, text: onboardingOutcomes.unavailable, error: true }); }
    finally { setBusy(null); }
  }

  if (!enabled) return null;
  if (failed) return <p className="state-message state-error" role="alert">The administrator list could not be read just now. Nothing is shown rather than guessed; reload to try again.</p>;
  if (rows === null) return <p className="field-hint" role="status">Loading administrators…</p>;
  if (!rows.length) return <p className="panel-copy">No administrators prepared yet.</p>;
  return <>
    <table className="admin-table"><thead><tr><th>Administrator</th><th>Status</th><th>Onboarding email</th><th>Next step</th>{!activated && <th><span className="sr-only">Actions</span></th>}</tr></thead><tbody>
      {rows.map(row => <tr key={row.principalId}>
        <td><strong>{row.name || row.email}</strong>{row.name && <><br /><span className="muted">{row.email}</span></>}</td>
        <td><StatusPill tone={STAGES[row.stage].tone}>{STAGES[row.stage].label}</StatusPill></td>
        <td>{row.stage === 'password_change_required' || row.onboarding.status !== 'none'
          ? <><StatusPill tone={COMMUNICATION[row.onboarding.status].tone}>{COMMUNICATION[row.onboarding.status].label}</StatusPill>
            {(row.onboarding.lastSentAt || row.onboarding.lastIssuedAt) && <small className="cell-note">{when(row.onboarding.status === 'issued' ? row.onboarding.lastIssuedAt : row.onboarding.lastSentAt)}</small>}
            {row.onboarding.status === 'submitted' && row.stage === 'password_change_required' && <small className="cell-note">Delivery not confirmed</small>}</>
          : <span className="muted">—</span>}</td>
        <td>{STAGES[row.stage].next}
          {notice?.principalId === row.principalId && <div className={notice.error ? 'field-error' : 'field-hint'} role={notice.error ? 'alert' : 'status'}>
            {notice.text} {notice.password && <TemporaryPassword value={notice.password} />}</div>}</td>
        {!activated && <td className="row-actions">
          {invitations && row.stage === 'password_change_required' && <button className="admin-button secondary small" type="button" disabled={busy !== null} onClick={() => void act(row, 'onboarding')}>
            {busy === `${row.principalId}:onboarding` ? 'Sending…' : row.onboarding.status === 'none' ? 'Send onboarding instructions' : 'Resend onboarding instructions'}</button>}
          {row.stage === 'password_change_required' && <button className="admin-button secondary small" type="button" disabled={busy !== null} onClick={() => void act(row, 'temporary-password')}>{busy === `${row.principalId}:temporary-password` ? 'Issuing…' : 'New temporary password'}</button>}
        </td>}
      </tr>)}
    </tbody></table>
    {invitations && <MailCheck />}
    {!activated && invitations && <p className="field-hint">Onboarding instructions are two emails: a welcome with the setup steps and a personal setup link that works once and expires. Sending again issues a new link; the earlier one stops working. Emails never contain a password. BRI shows whether the BRS mail server accepted the emails; delivery to the mailbox cannot be confirmed, but the status changes once the administrator completes account setup.</p>}
    {prompt}
  </>;
}
