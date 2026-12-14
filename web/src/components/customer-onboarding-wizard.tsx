'use client';

import { useState, type FormEvent } from 'react';
import './customer-administration.css';
import { lifecycleOutcomes, parseCreationPayload, type CreationPayload, type LifecycleOutcome } from '@/lib/customer-admin-client.mjs';
import { ORGANISATION_TYPES, organisationTypeLabel, suggestIdentifier } from '@/lib/customer-onboarding.mjs';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';

const STEPS = ['Organisation details', 'Organisation root', 'Initial administrators', 'Review and create'] as const;
type Response = { outcome: LifecycleOutcome; detail: string; field?: string; message?: string; receipt?: { tenantId?: string; reauthenticationRequired?: boolean } };
type Problem = { field?: string; message: string } | null;

const STEP_FOR_FIELD: Record<string, number> = { display_name: 0, tenant_id: 0, sector: 0, root_name: 1 };

export function CustomerOnboardingWizard({ enabled }: { enabled: boolean }) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [identifierEdited, setIdentifierEdited] = useState(false);
  const [sector, setSector] = useState('municipality');
  const [rootName, setRootName] = useState('');
  const [problem, setProblem] = useState<Problem>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Response | null>(null);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();

  const slug = (identifierEdited ? identifier : suggestIdentifier(name)).trim().toLowerCase();
  const draft = () => ({ tenant_id: `tenant-${slug}`, display_name: name, sector, root_name: rootName.trim() || name.trim() });
  const changed = () => { setProblem(null); setResult(null); };

  // First validation problem in the draft, if any (the same parser the server route uses).
  function firstProblem(): Problem {
    // Ask for the name first: an empty name also leaves the suggested identifier empty.
    const named = { ...draft(), tenant_id: 'tenant-name-check' };
    try { parseCreationPayload(named); } catch (error) {
      if ((error as { field?: string }).field === 'display_name') return { field: 'display_name', message: (error as Error).message };
    }
    try { parseCreationPayload(draft()); return null; }
    catch (error) { return { field: (error as { field?: string }).field, message: (error as Error).message }; }
  }
  function next(event: FormEvent) {
    event.preventDefault();
    const found = firstProblem();
    if (found && (STEP_FOR_FIELD[found.field ?? ''] ?? 0) <= step) { setProblem(found); return; }
    setProblem(null);
    setStep(value => Math.min(value + 1, STEPS.length - 1));
  }
  async function create() {
    const found = firstProblem();
    if (found) { setProblem(found); setStep(STEP_FOR_FIELD[found.field ?? ''] ?? 0); return; }
    if (pending || !enabled) return;
    const payload = parseCreationPayload(draft());
    setPending(true); setResult(null);
    try {
      const response = await withStepUp(ensureFresh, () => fetch('/api/platform/customers', { method: 'POST', credentials: 'same-origin',
        headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) }));
      if (!response) return;
      let body: Response | null = null;
      try { body = await response.json(); } catch { body = null; }
      const verified = response.status === 201 && body?.outcome === 'created' && body.receipt?.tenantId === payload.tenant_id;
      if (verified) setResult(body);
      else {
        const outcome: LifecycleOutcome = body?.outcome && body.outcome !== 'created' && Object.hasOwn(lifecycleOutcomes, body.outcome) ? body.outcome : 'unavailable';
        setResult({ outcome, detail: lifecycleOutcomes[outcome], field: body?.field, message: body?.message });
      }
    } catch { setResult({ outcome: 'unavailable', detail: lifecycleOutcomes.unavailable }); }
    finally { setPending(false); }
  }

  const err = (field: string) => problem?.field === field ? problem.message : undefined;
  const invalid = (field: string) => problem?.field === field ? true : undefined;
  const created = result?.outcome === 'created' ? result.receipt?.tenantId ?? null : null;
  const reauthenticate = result?.receipt?.reauthenticationRequired === true;

  if (created) return <div className="wizard-done" role="status">
    <div className="outcome-panel outcome-success"><p><strong>Customer created (server confirmed): <span className="mono">{created}</span>.</strong> {lifecycleOutcomes.created}</p></div>
    <h3>Next steps</h3>
    <ol className="next-steps">
      {reauthenticate && <li>Sign in again. Your session ended during creation.</li>}
      <li>Make sure two customer administrator accounts exist in BRI sign-in (Supabase Auth), each with its own email address. They may belong to the same person.</li>
      <li>On the customer’s page, prepare both accounts as initial administrators.</li>
      <li>Each account signs in with password and authenticator and confirms its own administrator access.</li>
      <li>Activate the customer once two accounts are eligible.</li>
    </ol>
    <p><a className="solid-link" href={`/platform-administration/customers/${encodeURIComponent(created)}`}>Open {name || 'the customer'} →</a></p>
  </div>;

  return <div className="wizard">
    <ol className="wizard-steps" aria-label="Customer creation steps">{STEPS.map((title, index) =>
      <li key={title} className={index === step ? 'is-current' : index < step ? 'is-done' : ''} aria-current={index === step ? 'step' : undefined}>
        <span aria-hidden="true">{index < step ? '✓' : index + 1}</span>{title}</li>)}</ol>

    {!enabled && <div className="integration-note" role="note">
      <p><strong>Customer creation is held in this environment.</strong> {lifecycleOutcomes.held} You can complete and review every step; nothing is sent.</p>
    </div>}

    <form className="admin-form wizard-form" onSubmit={next} noValidate aria-busy={pending}>
      {step === 0 && <fieldset><legend>Step 1 · Organisation details</legend>
        <label className="admin-field" htmlFor="org-name">Organisation name
          <input id="org-name" value={name} maxLength={120} autoComplete="organization" aria-invalid={invalid('display_name')}
            aria-describedby={err('display_name') ? 'org-name-error' : undefined}
            onChange={event => { setName(event.target.value); changed(); }} placeholder="e.g. Gemeente Noordlicht" />
          {err('display_name') && <span className="field-error" id="org-name-error" role="alert">{err('display_name')}</span>}</label>
        <label className="admin-field" htmlFor="org-id">Organisation identifier
          <span className="input-prefix"><span className="mono" aria-hidden="true">tenant-</span>
            <input id="org-id" className="mono" value={slug} maxLength={52} spellCheck={false} autoComplete="off" aria-invalid={invalid('tenant_id')}
              aria-describedby="org-id-hint" onChange={event => { setIdentifier(event.target.value); setIdentifierEdited(true); changed(); }} /></span>
          {err('tenant_id') ? <span className="field-error" role="alert">{err('tenant_id')}</span>
            : <span className="field-hint" id="org-id-hint">Permanent. Lowercase letters, digits and single hyphens. Suggested from the name until you edit it.</span>}</label>
        <label className="admin-field" htmlFor="org-type">Organisation type
          <select id="org-type" value={sector} aria-invalid={invalid('sector')} onChange={event => { setSector(event.target.value); changed(); }}>
            {ORGANISATION_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
          <span className="field-hint">Descriptive only. BRI applies no type-specific structure or behaviour.</span></label>
        <p className="field-hint" role="note">Contact details are not part of the customer record in this version of BRI, so none are collected here. Keep commercial contact details in the Black Raven Studios customer administration.</p>
      </fieldset>}

      {step === 1 && <fieldset><legend>Step 2 · Organisation root</legend>
        <p className="wizard-copy">Every customer starts with exactly one organisational root: the top of its structure. Departments, teams and other units are not imposed by BRI and are not part of customer creation.</p>
        <label className="admin-field" htmlFor="org-root">Root name
          <input id="org-root" value={rootName} maxLength={120} aria-invalid={invalid('root_name')} placeholder={name || 'Organisation name'}
            onChange={event => { setRootName(event.target.value); changed(); }} />
          {err('root_name') ? <span className="field-error" role="alert">{err('root_name')}</span>
            : <span className="field-hint">Defaults to the organisation name.</span>}</label>
      </fieldset>}

      {step === 2 && <fieldset><legend>Step 3 · Initial administrators</legend>
        <p className="wizard-copy">Administrators are prepared on the customer’s page after creation. What will be needed:</p>
        <ul className="requirement-list">
          <li><strong>Two administrator accounts.</strong> Existing BRI sign-in accounts, each with its own email address. They may belong to the same person.</li>
          <li><strong>Not your platform account.</strong> Platform authority never counts towards the customer’s minimum.</li>
          <li><strong>Own confirmation.</strong> Each account signs in with password and authenticator (TOTP) and confirms its own access; until then it is pending.</li>
          <li><strong>No access before activation.</strong> Prepared administrators gain nothing until the customer is activated, and knowledge access always needs explicit grants.</li>
        </ul>
      </fieldset>}

      {step === 3 && <fieldset><legend>Step 4 · Review and create</legend>
        <dl className="review-list">
          <div><dt>Organisation</dt><dd>{name.trim() || '—'}</dd></div>
          <div><dt>Identifier</dt><dd className="mono">tenant-{slug || '…'}</dd></div>
          <div><dt>Organisation type</dt><dd>{organisationTypeLabel(sector)}</dd></div>
          <div><dt>Organisation root</dt><dd>{rootName.trim() || name.trim() || '—'}</dd></div>
          <div><dt>Administrator minimum</dt><dd>2 eligible accounts before activation</dd></div>
        </dl>
        <p className="wizard-copy">Creation is audited and cannot be undone from the interface. It requires an authenticator verification within the last 15 minutes; if yours is older, BRI asks for a code here without losing your input. You stay signed in and do not become a member of the customer. Activation is a separate step.</p>
      </fieldset>}

      {problem && !problem.field && <p className="field-error" role="alert">{problem.message}</p>}
      <div className="admin-form-actions">
        {step > 0 && <button type="button" className="admin-button secondary" onClick={() => { setStep(step - 1); setProblem(null); }} disabled={pending}>Back</button>}
        {step < 3 && <button type="submit" className="admin-button">Continue</button>}
        {step === 3 && <button type="button" className="admin-button" onClick={() => void create()} disabled={!enabled || pending}>{pending ? 'Creating…' : 'Create customer'}</button>}
      </div>
    </form>
    {prompt}
    {result && result.outcome !== 'created' && <div className="outcome-panel outcome-error" role="alert"><p><strong>Not created.</strong> {result.message ?? result.detail}</p></div>}
  </div>;
}
