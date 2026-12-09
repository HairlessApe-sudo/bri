'use client';

import { useState, type FormEvent } from 'react';
import './customer-administration.css';
import {
  ADMINISTRATOR_FLOOR, contractEntry, customerKinds, onboardingDraftDocument,
  validateAdministratorNominations, validateCustomerDraft,
} from '@/lib/customer-administration.mjs';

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

export function AdministratorPreparationForm({ customer }: { customer: { id: string; name: string; tenantId: string } }) {
  const [rows, setRows] = useState(Array.from({ length: ADMINISTRATOR_FLOOR }, () => ({ displayName: '', email: '' })));
  const [result, setResult] = useState<ReturnType<typeof validateAdministratorNominations> | null>(null);
  const [draft, setDraft] = useState<ReturnType<typeof onboardingDraftDocument> | null>(null);
  function update(index: number, key: 'displayName' | 'email', value: string) {
    setRows(previous => previous.map((row, i) => i === index ? { ...row, [key]: value } : row)); setDraft(null);
  }
  function prepare(event: FormEvent) {
    event.preventDefault();
    const checked = validateAdministratorNominations(rows);
    setResult(checked);
    setDraft(checked.ok ? onboardingDraftDocument({ customer: { id: customer.id, name: customer.name, tenantId: customer.tenantId }, administrators: checked.nominations }) : null);
  }
  return <>
    <Unavailable capability="administrator-preparation" />
    <form className="admin-form" onSubmit={prepare} noValidate>
      {rows.map((row, index) => <fieldset key={index}><legend>Administrator account {index + 1}</legend>
        <Field id={`admin-${index}-name`} label="Name" error={result?.errors[index]?.displayName}><input id={`admin-${index}-name`} value={row.displayName} maxLength={120} onChange={event => update(index, 'displayName', event.target.value)} aria-invalid={result?.errors[index]?.displayName ? true : undefined} /></Field>
        <Field id={`admin-${index}-email`} label="Account email" error={result?.errors[index]?.email}><input id={`admin-${index}-email`} type="email" value={row.email} maxLength={254} onChange={event => update(index, 'email', event.target.value)} aria-invalid={result?.errors[index]?.email ? true : undefined} /></Field>
      </fieldset>)}
      <p className="field-hint">Each administrator needs a separate account. Both accounts may belong to the same person. Platform administrator accounts do not count.</p>
      {result && !result.ok && <p className="field-error" role="alert">{result.form}</p>}
      <div className="admin-form-actions">
        <button className="admin-button secondary" type="button" onClick={() => { setRows(previous => [...previous, { displayName: '', email: '' }]); setDraft(null); }} disabled={rows.length >= 6}>Add administrator</button>
        <button className="admin-button" type="submit">Validate and prepare draft</button>
        <button className="admin-button secondary" type="button" disabled title="Awaiting backend integration">Send invitations</button>
      </div>
    </form>
    {draft && <div className="draft-result" role="status">
      <p><strong>Administrator preparation draft, not submitted.</strong> No account, invitation or grant has been created.</p>
      <div className="export-row"><button type="button" onClick={() => downloadJson(`bri-administrators-draft-${customer.id}.json`, draft)}>Download review draft (JSON)</button></div>
      <pre>{JSON.stringify(draft, null, 2)}</pre>
    </div>}
  </>;
}
