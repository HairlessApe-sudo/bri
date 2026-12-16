'use client';

import { useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import './customer-administration.css';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { lifecycleOutcomes, parseCreationPayload, parsePreparationPayload, parseRecoveryPayload, preparationOutcomes, type CreationPayload, type LifecycleOutcome, type PreparationOutcome, type PreparationPayload, type RecoveryPayload } from '@/lib/customer-admin-client.mjs';

function Field({ id, label, error, hint, children }: { id: string; label: string; error?: string; hint?: string; children: React.ReactNode }) {
  return <label className="admin-field" htmlFor={id}>{label}{children}
    {hint && !error && <span className="field-hint" id={`${id}-hint`}>{hint}</span>}
    {error && <span className="field-error" id={`${id}-error`} role="alert">{error}</span>}</label>;
}

type LifecycleResponse = { outcome: LifecycleOutcome; detail: string; field?: string; message?: string; receipt?: Record<string, unknown> };

async function postLifecycle(url: string, body?: unknown): Promise<{ status: number; body: LifecycleResponse | null }> {
  const response = await fetch(url, { method: 'POST', credentials: 'same-origin',
    ...(body === undefined ? {} : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }) });
  let parsed: LifecycleResponse | null = null;
  try { parsed = await response.json(); } catch { parsed = null; }
  return { status: response.status, body: parsed };
}

function Outcome({ result, success }: { result: LifecycleResponse; success: LifecycleOutcome }) {
  const ok = result.outcome === success;
  return <div className={ok ? 'outcome-panel outcome-success' : 'outcome-panel outcome-error'} role={ok ? 'status' : 'alert'}>
    <p><strong>{ok ? 'Done (server confirmed).' : 'Not completed.'}</strong> {result.message ?? result.detail}</p>
  </div>;
}

const CREATED_SESSION_ENDED = 'Your session ended; sign in again to continue.';

const SECTORS = [['municipality', 'Municipality'], ['internal-development', 'Internal development'], ['public-sector', 'Other public sector']] as const;

export function ActivationControl({ customer, freshness }: { customer: { name: string; tenantId: string }; freshness?: number }) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<LifecycleResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp(freshness);
  async function submit() {
    setPending(true); setResult(null);
    try {
      const sent = await withStepUp(ensureFresh, () => postLifecycle(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/activation`));
      if (!sent) return;
      const { status, body } = sent;
      const verified = status === 200 && body?.outcome === 'activated' && (body.receipt as { tenantId?: string } | undefined)?.tenantId === customer.tenantId;
      const outcome: LifecycleOutcome = verified ? 'activated' : body?.outcome && body.outcome !== 'activated' ? body.outcome : 'unavailable';
      setResult({ outcome, detail: lifecycleOutcomes[outcome] });
      setConfirming(false);
      if (verified) router.refresh();
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }
  return <div className="activation-control">
    {!confirming && <button className="admin-button" type="button" onClick={() => { setConfirming(true); setResult(null); }}>Activate {customer.name}…</button>}
    {confirming && <div className="confirm-panel" role="alertdialog" aria-modal="false" aria-labelledby="confirm-activate-title">
      <h3 id="confirm-activate-title">Activate {customer.name}?</h3>
      <p>Activation cannot be undone and is recorded in the audit history. At the moment you confirm, BRI checks again that at least two customer administrators are eligible. Activation does not give you or anyone else access to the customer’s knowledge.</p>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending} autoFocus>{pending ? 'Activating…' : 'Activate customer'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setConfirming(false)} disabled={pending}>Cancel</button></div>
    </div>}
    {prompt}
    {result && <Outcome result={result} success="activated" />}
  </div>;
}

export function AwaitingActivation() {
  return <div className="outcome-panel outcome-success onboarding-complete" role="status">
    <p><strong>Administrator access confirmed — your organisation is awaiting activation.</strong></p>
    <p>You have completed your part of the onboarding: your password, your authenticator app and your confirmation are in place. Black Raven Studios activates your organisation in BRI once at least two of its administrators have confirmed their access.</p>
    <p>There is nothing else to do now. After activation, sign in at <a href="/login">bri.brstudios.nl</a> with your email address, password and authenticator code to open your organisation’s workspace.</p>
  </div>;
}

export function AdministratorConfirmation({ enabled }: { enabled: boolean }) {
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<(LifecycleResponse & { tenantId?: string; first?: boolean }) | null>(null);
  // After confirmation: can this account open its workspace yet? Only the BRI API decides (session start).
  const [access, setAccess] = useState<'checking' | 'awaiting-activation' | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  async function submit() {
    setPending(true); setResult(null); setAccess(null);
    try {
      const sent = await withStepUp(ensureFresh, () => postLifecycle('/api/customer-administrator/confirmation'));
      if (!sent) return;
      const { status, body } = sent;
      const receipt = body?.receipt as { tenantId?: string; firstConfirmation?: boolean } | undefined;
      const verified = status === 200 && body?.outcome === 'confirmed' && typeof receipt?.tenantId === 'string';
      const outcome: LifecycleOutcome = verified ? 'confirmed' : body?.outcome && body.outcome !== 'confirmed' ? body.outcome : 'unavailable';
      setResult({ outcome, detail: lifecycleOutcomes[outcome], tenantId: receipt?.tenantId, first: receipt?.firstConfirmation });
      if (verified) {
        setAccess('checking');
        try {
          // A BRI session starts once the account has active access; the workspace then decides whether the
          // organisation is active (it redirects back here with the awaiting-activation status if not).
          const session = await fetch('/api/bri/v1/auth/session', { method: 'POST', credentials: 'same-origin', cache: 'no-store' });
          if (session.status === 201) { window.location.assign('/workspace'); return; }
          setAccess('awaiting-activation');
        } catch { setAccess('awaiting-activation'); }
      }
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }
  if (!enabled) return <p className="field-hint" role="note">{lifecycleOutcomes.held}</p>;
  if (result?.outcome === 'confirmed' && access === 'awaiting-activation') return <AwaitingActivation />;
  return <div>
    <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending || access === 'checking'}>{pending || access === 'checking' ? 'Confirming…' : 'Confirm my administrator access'}</button>
    {prompt}
    {result && result.outcome !== 'confirmed' && <div className="outcome-panel outcome-error" role="alert">
      <p><strong>Not confirmed.</strong> {result.detail}</p>
    </div>}
  </div>;
}

// Administrator recovery (0008): prepare one replacement account while the customer is
// below its administrator minimum. The backend decides whether recovery applies.
export function RecoveryAdministratorForm({ customer, enabled, freshness }: { customer: { name: string; tenantId: string }; enabled: boolean; freshness?: number }) {
  const router = useRouter();
  const [row, setRow] = useState({ provider_user_id: '', mailbox: '' });
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  const [confirming, setConfirming] = useState<RecoveryPayload | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<LifecycleResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp(freshness);
  const update = (key: 'provider_user_id' | 'mailbox', value: string) => { setRow(previous => ({ ...previous, [key]: value })); setFieldError(null); setConfirming(null); setResult(null); };
  function review(event: FormEvent) {
    event.preventDefault();
    try { setConfirming(parseRecoveryPayload(row)); setFieldError(null); }
    catch (error) { setFieldError({ field: (error as { field?: string }).field, message: (error as Error).message }); }
  }
  async function submit() {
    if (!confirming || pending) return;
    setPending(true); setResult(null);
    try {
      const sent = await withStepUp(ensureFresh, () => postLifecycle(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/recovery-administrators`, confirming));
      if (!sent) return;
      const { status, body } = sent;
      const receipt = body?.receipt as { principalId?: string } | undefined;
      const verified = status === 201 && body?.outcome === 'recovery-prepared' && typeof receipt?.principalId === 'string';
      const outcome: LifecycleOutcome = verified ? 'recovery-prepared' : body?.outcome && body.outcome !== 'recovery-prepared' && Object.hasOwn(lifecycleOutcomes, body.outcome) ? body.outcome : 'unavailable';
      setResult({ outcome, detail: lifecycleOutcomes[outcome], receipt: verified ? receipt : undefined });
      if (verified) { setConfirming(null); setRow({ provider_user_id: '', mailbox: '' }); router.refresh(); }
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }
  const error = (field: string) => fieldError?.field === field ? fieldError.message : undefined;
  return <div className="recovery-form">
    <h3>Prepare a replacement administrator</h3>
    <p className="field-hint">Use this only when the customer has lost administrator accounts (for example after a suspension). BRI accepts it only while fewer than the minimum number of administrator accounts remain; it never grows the administrator group. Needs a recent authenticator verification; BRI asks for a code here if required.</p>
    {!enabled && <div className="integration-note" role="note"><p><strong>Held in this environment.</strong> {lifecycleOutcomes.held} The form validates input but does not send it.</p></div>}
    <form className="admin-form" onSubmit={review} noValidate aria-busy={pending}>
      <fieldset disabled={pending}><legend>Replacement account</legend>
        <Field id="recovery-id" label="Supabase user ID" hint="An existing BRI sign-in account (UUID). Not your platform account." error={error('recovery.provider_user_id')}>
          <input id="recovery-id" className="mono" value={row.provider_user_id} maxLength={36} spellCheck={false} autoComplete="off" onChange={event => update('provider_user_id', event.target.value)} aria-invalid={error('recovery.provider_user_id') ? true : undefined} /></Field>
        <Field id="recovery-email" label="Account email" error={error('recovery.mailbox')}>
          <input id="recovery-email" type="email" value={row.mailbox} maxLength={254} autoComplete="off" onChange={event => update('mailbox', event.target.value)} aria-invalid={error('recovery.mailbox') ? true : undefined} /></Field>
      </fieldset>
      {fieldError && !fieldError.field?.startsWith('recovery.') && <p className="field-error" role="alert">{fieldError.message}</p>}
      <div className="admin-form-actions"><button className="admin-button" type="submit" disabled={!enabled || pending}>Review replacement</button></div>
    </form>
    {confirming && enabled && <div className="confirm-panel" role="alertdialog" aria-modal="false" aria-labelledby="confirm-recovery-title">
      <h3 id="confirm-recovery-title">Prepare {confirming.mailbox} as a replacement administrator for {customer.name}?</h3>
      <p>The account becomes a pending administrator of <span className="mono">{customer.tenantId}</span>. It gains access only after it signs in with password and authenticator and confirms its own access. This is audited.</p>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending} autoFocus>{pending ? 'Preparing…' : 'Prepare replacement'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setConfirming(null)} disabled={pending}>Cancel</button></div>
    </div>}
    {prompt}
    {result && <div className={result.outcome === 'recovery-prepared' ? 'outcome-panel outcome-success' : 'outcome-panel outcome-error'} role={result.outcome === 'recovery-prepared' ? 'status' : 'alert'}>
      <p><strong>{result.outcome === 'recovery-prepared' ? 'Prepared (server confirmed).' : 'Not prepared.'}</strong> {result.detail}</p></div>}
  </div>;
}
