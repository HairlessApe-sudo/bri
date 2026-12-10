'use client';

import { useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import './customer-administration.css';
import {
  contractEntry, customerKinds, onboardingDraftDocument, validateCustomerDraft,
} from '@/lib/customer-administration.mjs';
import { parsePreparationPayload, preparationOutcomes, type PreparationOutcome, type PreparationPayload } from '@/lib/customer-admin-client.mjs';

function downloadJson(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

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

export function CustomerCreationForm() {
  const [values, setValues] = useState({ displayName: '', slug: '', kind: 'customer', primaryContactEmail: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState<ReturnType<typeof onboardingDraftDocument> | null>(null);
  const set = (key: keyof typeof values) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setValues(previous => ({ ...previous, [key]: event.target.value })); setDraft(null);
  };
  function prepare(event: FormEvent) {
    event.preventDefault();
    const result = validateCustomerDraft(values);
    setErrors(result.errors);
    setDraft(result.ok ? onboardingDraftDocument({ customer: result.draft }) : null);
  }
  const invalid = (key: string) => (errors[key] ? true : undefined);
  return <>
    <Unavailable capability="customer-create" />
    <form className="admin-form" onSubmit={prepare} noValidate>
      <fieldset><legend>Customer</legend>
        <Field id="customer-name" label="Customer name" error={errors.displayName}><input id="customer-name" value={values.displayName} onChange={set('displayName')} maxLength={120} aria-invalid={invalid('displayName')} placeholder="Gemeente Noordlicht" /></Field>
        <Field id="customer-slug" label="Customer identifier" error={errors.slug} hint={values.slug ? `Proposed tenant: tenant-${values.slug.trim().toLowerCase()}` : 'Lowercase, used for the proposed tenant identifier.'}><input id="customer-slug" value={values.slug} onChange={set('slug')} maxLength={40} aria-invalid={invalid('slug')} placeholder="black-raven-studios" /></Field>
        <Field id="customer-kind" label="Customer type" error={errors.kind}><select id="customer-kind" value={values.kind} onChange={set('kind')} aria-invalid={invalid('kind')}>{Object.entries(customerKinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
        <Field id="customer-contact" label="Primary contact email" error={errors.primaryContactEmail} hint="Contact for onboarding coordination. Not an invitation and not an administrator account."><input id="customer-contact" type="email" value={values.primaryContactEmail} onChange={set('primaryContactEmail')} maxLength={254} aria-invalid={invalid('primaryContactEmail')} /></Field>
      </fieldset>
      <div className="admin-form-actions">
        <button className="admin-button" type="submit">Validate and prepare draft</button>
        <button className="admin-button secondary" type="button" disabled title="Awaiting backend integration">Create customer</button>
      </div>
    </form>
    {draft && <div className="draft-result" role="status">
      <p><strong>Draft prepared, not submitted.</strong> No customer exists until a supported backend operation creates it.</p>
      <div className="export-row"><button type="button" onClick={() => downloadJson(`bri-customer-draft-${draft.customer?.slug}.json`, draft)}>Download review draft (JSON)</button></div>
      <pre>{JSON.stringify(draft, null, 2)}</pre>
    </div>}
  </>;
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
      const response = await fetch(`/api/platform/customers/${encodeURIComponent(customer.tenantId)}/initial-administrators`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify(confirming),
      });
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
    {result && <div className={result.outcome === 'prepared' ? 'outcome-panel outcome-success' : 'outcome-panel outcome-error'} role={result.outcome === 'prepared' ? 'status' : 'alert'}>
      <p><strong>{result.outcome === 'prepared' ? 'Prepared (server confirmed).' : 'Not prepared.'}</strong> {result.message ?? result.detail}</p>
      {result.receipt && <p className="mono">Pending principals: {result.receipt.principalIds.join(', ')}</p>}
    </div>}
  </>;
}
