'use client';

import { useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import './customer-administration.css';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import {
  contractEntry,
} from '@/lib/customer-administration.mjs';
import { lifecycleOutcomes, parseCreationPayload, parsePreparationPayload, parseRecoveryPayload, preparationOutcomes, type CreationPayload, type LifecycleOutcome, type PreparationOutcome, type PreparationPayload, type RecoveryPayload } from '@/lib/customer-admin-client.mjs';

function Field({ id, label, error, hint, children }: { id: string; label: string; error?: string; hint?: string; children: React.ReactNode }) {
  return <label className="admin-field" htmlFor={id}>{label}{children}
    {hint && !error && <span className="field-hint" id={`${id}-hint`}>{hint}</span>}
    {error && <span className="field-error" id={`${id}-error`} role="alert">{error}</span>}</label>;
}

function Unavailable({ capability }: { capability: string }) {
  const entry = contractEntry(capability);
  return <div className="integration-note" role="note">
    <p><strong>Submission unavailable.</strong> {entry.capability} is not yet exposed by a supported BRI backend operation. You can prepare and download a review draft; nothing is created, invited or granted.</p>
    <p className="mono">Integration boundary: {entry.method} {entry.path}</p>
  </div>;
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

export function CustomerCreationForm({ enabled }: { enabled: boolean }) {
  const [values, setValues] = useState({ displayName: '', slug: '', sector: 'municipality', rootName: '' });
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  const [confirming, setConfirming] = useState<CreationPayload | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<LifecycleResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const entry = contractEntry('customer-create');
  const set = (key: keyof typeof values) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setValues(previous => ({ ...previous, [key]: event.target.value })); setConfirming(null); setResult(null); setFieldError(null);
  };
  const payload = () => ({ tenant_id: `tenant-${values.slug.trim().toLowerCase()}`, display_name: values.displayName,
    sector: values.sector, root_name: values.rootName.trim() || values.displayName });
  function review(event: FormEvent) {
    event.preventDefault();
    try { setConfirming(parseCreationPayload(payload())); }
    catch (error) { setFieldError({ field: (error as { field?: string }).field, message: (error as Error).message }); }
  }
  async function submit() {
    if (!confirming || pending) return;
    setPending(true); setResult(null);
    try {
      const sent = await withStepUp(ensureFresh, () => postLifecycle('/api/platform/customers', confirming));
      if (!sent) return;
      const { status, body } = sent;
      const verified = status === 201 && body?.outcome === 'created' && (body.receipt as { tenantId?: string } | undefined)?.tenantId === confirming.tenant_id;
      setResult(verified ? body! : { outcome: body?.outcome && body.outcome !== 'created' ? body.outcome : 'unavailable', detail: lifecycleOutcomes[body?.outcome && body.outcome !== 'created' ? body.outcome : 'unavailable'], field: body?.field, message: body?.message });
      if (verified) setConfirming(null);
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }
  const err = (field: string) => fieldError?.field === field ? fieldError.message : undefined;
  const created = result?.outcome === 'created' ? (result.receipt as { tenantId: string }).tenantId : null;
  const reauthenticate = result?.outcome === 'created' && (result.receipt as { reauthenticationRequired?: boolean }).reauthenticationRequired === true;
  return <>
    {!enabled && <div className="integration-note" role="note">
      <p><strong>Held in this environment.</strong> {lifecycleOutcomes.held} The form validates input but does not send it.</p>
      <p className="mono">{entry.method} {entry.path}</p></div>}
    {created ? <div className="outcome-panel outcome-success" role="status">
        <p><strong>Customer created (server confirmed): <span className="mono">{created}</span>.</strong> {lifecycleOutcomes.created}{reauthenticate ? ` ${CREATED_SESSION_ENDED}` : ''}</p>
        <p>Next: make sure the two administrator accounts exist in BRI sign-in, then prepare them on the customer’s page.</p>
        <p><a className="text-link" href={`/platform-administration/customers/${encodeURIComponent(created)}`}>Open the customer →</a></p></div>
    : <form className="admin-form" onSubmit={review} noValidate aria-busy={pending}>
      <fieldset disabled={pending}><legend>Customer</legend>
        <Field id="customer-name" label="Customer name" error={err('display_name')}><input id="customer-name" value={values.displayName} onChange={set('displayName')} maxLength={120} aria-invalid={err('display_name') ? true : undefined} placeholder="Gemeente Noordlicht" /></Field>
        <Field id="customer-slug" label="Customer identifier" error={err('tenant_id')} hint={`Tenant: tenant-${values.slug.trim().toLowerCase() || '…'} · cannot be changed later`}><input id="customer-slug" className="mono" value={values.slug} onChange={set('slug')} maxLength={50} aria-invalid={err('tenant_id') ? true : undefined} placeholder="black-raven-studios" autoComplete="off" spellCheck={false} /></Field>
        <Field id="customer-sector" label="Sector" error={err('sector')}><select id="customer-sector" value={values.sector} onChange={set('sector')}>{SECTORS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
        <Field id="customer-root" label="Organisation root name" error={err('root_name')} hint="Top of the customer’s organisational structure. Defaults to the customer name."><input id="customer-root" value={values.rootName} onChange={set('rootName')} maxLength={120} placeholder={values.displayName || 'Gemeente Noordlicht'} /></Field>
      </fieldset>
      {fieldError && !fieldError.field && <p className="field-error" role="alert">{fieldError.message}</p>}
      <p className="field-hint">Creates the customer with exactly one organisational root and a minimum of two customer administrators. You do not become a member of the customer: platform authority covers its provisioning and administrator lifecycle only and never grants access to its knowledge, documents or AI conversations. Needs an authenticator verification within the last 15 minutes; BRI asks for a code inline if required.</p>
      <div className="admin-form-actions"><button className="admin-button" type="submit" disabled={!enabled || pending}>Review customer</button></div>
    </form>}
    {confirming && enabled && !created && <div className="confirm-panel" role="alertdialog" aria-modal="false" aria-labelledby="confirm-create-title">
      <h3 id="confirm-create-title">Create {confirming.display_name}?</h3>
      <p>Tenant <span className="mono">{confirming.tenant_id}</span> · sector {confirming.sector} · root “{confirming.root_name}”. This is audited and cannot be undone from the interface. You stay signed in; you do not become a member of the customer.</p>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending} autoFocus>{pending ? 'Creating…' : 'Create customer'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setConfirming(null)} disabled={pending}>Cancel</button></div>
    </div>}
    {prompt}
    {result && result.outcome !== 'created' && <Outcome result={result} success="created" />}
  </>;
}

export function ActivationControl({ customer }: { customer: { name: string; tenantId: string } }) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<LifecycleResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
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
      <p>Activation is one-way and audited. BRI checks again, at this moment, that at least two customer administrator accounts are eligible. Activation does not grant you or anyone knowledge access.</p>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending} autoFocus>{pending ? 'Activating…' : 'Activate customer'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setConfirming(false)} disabled={pending}>Cancel</button></div>
    </div>}
    {prompt}
    {result && <Outcome result={result} success="activated" />}
  </div>;
}

export function AdministratorConfirmation({ enabled }: { enabled: boolean }) {
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<(LifecycleResponse & { tenantId?: string; first?: boolean }) | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  async function submit() {
    setPending(true); setResult(null);
    try {
      const sent = await withStepUp(ensureFresh, () => postLifecycle('/api/customer-administrator/confirmation'));
      if (!sent) return;
      const { status, body } = sent;
      const receipt = body?.receipt as { tenantId?: string; firstConfirmation?: boolean } | undefined;
      const verified = status === 200 && body?.outcome === 'confirmed' && typeof receipt?.tenantId === 'string';
      const outcome: LifecycleOutcome = verified ? 'confirmed' : body?.outcome && body.outcome !== 'confirmed' ? body.outcome : 'unavailable';
      setResult({ outcome, detail: lifecycleOutcomes[outcome], tenantId: receipt?.tenantId, first: receipt?.firstConfirmation });
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }
  if (!enabled) return <p className="field-hint" role="note">{lifecycleOutcomes.held}</p>;
  return <div>
    <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending}>{pending ? 'Confirming…' : 'Confirm my administrator access'}</button>
    {prompt}
    {result && <div className={result.outcome === 'confirmed' ? 'outcome-panel outcome-success' : 'outcome-panel outcome-error'} role={result.outcome === 'confirmed' ? 'status' : 'alert'}>
      <p><strong>{result.outcome === 'confirmed' ? (result.first ? 'Administrator access confirmed.' : 'Eligibility refreshed.') : 'Not confirmed.'}</strong> {result.detail}</p>
      {result.outcome === 'confirmed' && <p>Customer <span className="mono">{result.tenantId}</span>. If the customer is already active, continue to <a href="/workspace">your workspace</a>.</p>}
    </div>}
  </div>;
}

type PreparationResponse = { outcome: PreparationOutcome; detail: string; field?: string; message?: string; receipt?: { status: 'pending'; principalIds: string[] } };

export function AdministratorPreparationForm({ customer, enabled }: { customer: { id: string; name: string; tenantId: string }; enabled: boolean }) {
  const router = useRouter();
  const blank = { provider_user_id: '', mailbox: '' };
  const [rows, setRows] = useState([{ ...blank }, { ...blank }]);
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  const [confirming, setConfirming] = useState<PreparationPayload | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<PreparationResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const entry = contractEntry('administrator-preparation');
  const slot = ['first', 'second'] as const;
  function update(index: number, key: 'provider_user_id' | 'mailbox', value: string) {
    setRows(previous => previous.map((row, i) => i === index ? { ...row, [key]: value } : row));
    setFieldError(null); setConfirming(null); setResult(null);
  }
  function review(event: FormEvent) {
    event.preventDefault();
    try { setConfirming(parsePreparationPayload({ first: rows[0], second: rows[1] })); setFieldError(null); }
    catch (error) { setFieldError({ field: (error as { field?: string }).field, message: (error as Error).message }); }
  }
  async function submit() {
    if (!confirming || pending) return;
    setPending(true); setResult(null);
    try {
      const response = await withStepUp(ensureFresh, () => fetch(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/initial-administrators`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify(confirming),
      }));
      if (!response) return;
      let body: PreparationResponse | null = null;
      try { body = await response.json(); } catch { body = null; }
      const outcome: PreparationOutcome = body?.outcome && Object.hasOwn(preparationOutcomes, body.outcome) ? body.outcome : 'unavailable';
      const verified = outcome === 'prepared' && response.status === 201 && body?.receipt?.principalIds?.length === 2;
      setResult(verified ? body! : { outcome: outcome === 'prepared' ? 'unavailable' : outcome, detail: preparationOutcomes[outcome === 'prepared' ? 'unavailable' : outcome], field: body?.field, message: body?.message });
      if (verified) { setConfirming(null); setRows([{ ...blank }, { ...blank }]); router.refresh(); }
    } catch {
      setResult({ outcome: 'unavailable', detail: preparationOutcomes.unavailable });
    } finally { setPending(false); }
  }
  const invalid = (field: string) => (fieldError?.field === field ? true : undefined);
  return <>
    {!enabled && <div className="integration-note" role="note">
      <p><strong>Held in this environment.</strong> {preparationOutcomes.held} The backend operation exists; the form validates input but does not send it.</p>
      <p className="mono">{entry.method} {entry.path.replace('{tenant_id}', customer.tenantId)}</p>
    </div>}
    <form className="admin-form" onSubmit={review} noValidate aria-busy={pending}>
      {rows.map((row, index) => <fieldset key={index} disabled={pending}><legend>Administrator account {index + 1}</legend>
        <Field id={`admin-${index}-id`} label="Supabase user ID" hint="The existing Auth account’s user ID (UUID). The account is not created or invited here." error={fieldError?.field === `${slot[index]}.provider_user_id` ? fieldError.message : undefined}>
          <input id={`admin-${index}-id`} value={row.provider_user_id} maxLength={36} spellCheck={false} autoComplete="off" onChange={event => update(index, 'provider_user_id', event.target.value)} aria-invalid={invalid(`${slot[index]}.provider_user_id`)} className="mono" /></Field>
        <Field id={`admin-${index}-email`} label="Account email" error={fieldError?.field === `${slot[index]}.mailbox` ? fieldError.message : undefined}>
          <input id={`admin-${index}-email`} type="email" value={row.mailbox} maxLength={254} autoComplete="off" onChange={event => update(index, 'mailbox', event.target.value)} aria-invalid={invalid(`${slot[index]}.mailbox`)} /></Field>
      </fieldset>)}
      <p className="field-hint">Exactly two separate accounts. Both may belong to the same person; your own platform account cannot be one of them. Requires authenticator verification within the last 15 minutes.</p>
      {fieldError && !fieldError.field && <p className="field-error" role="alert">{fieldError.message}</p>}
      <div className="admin-form-actions">
        <button className="admin-button" type="submit" disabled={!enabled || pending}>Review preparation</button>
      </div>
    </form>
    {confirming && enabled && <div className="confirm-panel" role="alertdialog" aria-modal="false" aria-labelledby="confirm-prep-title" aria-describedby="confirm-prep-copy">
      <h3 id="confirm-prep-title">Prepare two pending administrators for {customer.name}?</h3>
      <p id="confirm-prep-copy">This records two pending customer administrator assignments in BRI for <span className="mono">{customer.tenantId}</span>. It does not send invitations, set passwords, grant knowledge access or activate the customer. It is audited and cannot be repeated for the same accounts.</p>
      <ul>{[confirming.first, confirming.second].map(target => <li key={target.provider_user_id}><strong>{target.mailbox}</strong> <span className="mono">{target.provider_user_id}</span></li>)}</ul>
      <div className="admin-form-actions">
        <button className="admin-button" type="button" onClick={() => void submit()} disabled={pending} autoFocus>{pending ? 'Preparing…' : 'Prepare administrators'}</button>
        <button className="admin-button secondary" type="button" onClick={() => setConfirming(null)} disabled={pending}>Cancel</button>
      </div>
    </div>}
    {prompt}
    {result && <div className={result.outcome === 'prepared' ? 'outcome-panel outcome-success' : 'outcome-panel outcome-error'} role={result.outcome === 'prepared' ? 'status' : 'alert'}>
      <p><strong>{result.outcome === 'prepared' ? 'Prepared (server confirmed).' : 'Not prepared.'}</strong> {result.message ?? result.detail}</p>
      {result.receipt && <p className="mono">Pending principals: {result.receipt.principalIds.join(', ')}</p>}
    </div>}
  </>;
}

// Administrator recovery (0008): prepare one replacement account while the customer is
// below its administrator minimum. The backend decides whether recovery applies.
export function RecoveryAdministratorForm({ customer, enabled }: { customer: { name: string; tenantId: string }; enabled: boolean }) {
  const router = useRouter();
  const [row, setRow] = useState({ provider_user_id: '', mailbox: '' });
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  const [confirming, setConfirming] = useState<RecoveryPayload | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<LifecycleResponse | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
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
    <p className="field-hint">Use this only when the customer has lost administrator accounts (for example after a suspension). BRI accepts it only while fewer than the minimum number of administrator accounts remain; it never grows the administrator group. Requires authenticator verification within the last 15 minutes.</p>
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
