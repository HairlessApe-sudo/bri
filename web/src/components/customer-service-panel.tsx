'use client';

import { useCallback, useEffect, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { call, formatWhen } from '@/lib/workspace-client';

type Service = { status: 'active' | 'suspended'; reason: string | null; changed_at: string | null; changed_via: string | null;
  history: { status: string; reason: string; at: string; via: string }[]; sessions_ended?: number };

// BRS Platform Administration: suspend or reactivate a whole customer. Suspension blocks the customer's BRI environment
// for everyone (website and API) and signs its people out; it deletes nothing and keeps every setting and entitlement.
export function CustomerServicePanel({ tenantId, customerName, freshness }: { tenantId: string; customerName: string; freshness?: number }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp(freshness);
  const [state, setState] = useState<Service | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState('');
  const [notice, setNotice] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const path = `platform/customers/${encodeURIComponent(tenantId)}/service`;
  const load = useCallback(async () => {
    const r = await call<Service>(path);
    if (r.ok && r.data) { setState(r.data); setError(null); } else setError(r.detail);
  }, [path]);
  useEffect(() => { void load(); }, [load]);
  const suspended = state?.status === 'suspended';
  async function change() {
    if (reason.trim().length < 3) { setNotice({ tone: 'error', text: 'Give a reason of at least 3 characters.' }); return; }
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<Service>(path, { method: 'PUT', body: { suspended: !suspended, reason: reason.trim() } }));
      if (!sent) return;
      if (!sent.ok || !sent.data) { setNotice({ tone: 'error', text: sent.detail }); return; }
      setState(sent.data); setConfirming(false); setReason('');
      setNotice({ tone: 'success', text: sent.data.status === 'suspended'
        ? `${customerName} is suspended. ${sent.data.sessions_ended ? `${sent.data.sessions_ended} ${sent.data.sessions_ended === 1 ? 'person was' : 'people were'} signed out. ` : ''}Nothing was deleted. The change is in the audit history.`
        : `${customerName} is active again. Its people sign in as usual. The change is in the audit history.` });
    } finally { setBusy(false); }
  }
  return <section className="content-panel" id="customer-access" aria-labelledby="customer-access-title" data-customer-service={state?.status ?? ''}>
    <div className="panel-toolbar"><div><p className="section-kicker">CUSTOMER LIFECYCLE</p><h2 id="customer-access-title">Customer access</h2></div>
      {state && <span className={`status-pill ${suspended ? 'status-warning' : 'status-positive'}`}>{suspended ? 'Suspended' : 'Active'}</span>}</div>
    <p className="field-hint">Suspending {customerName} blocks its BRI environment for everyone, on the website and through the API, and signs its people out. Its data, organisation structure, users, roles, knowledge, history and modules are kept. Reactivating restores access as it was; people sign in again with their authenticator.</p>
    {error && <p className="field-error" role="alert">{error}</p>}
    {!state && !error && <p className="field-hint" role="status">Loading…</p>}
    {state && <dl className="provenance-grid setup-mode-facts">
      <div><dt>Status</dt><dd>{suspended ? 'Suspended' : 'Active'}</dd></div>
      <div><dt>Since</dt><dd>{state.changed_at ? formatWhen(state.changed_at) : 'Created'}</dd></div>
      <div><dt>Reason</dt><dd>{state.reason ?? '—'}</dd></div>
    </dl>}
    {state && !confirming && <button className={`admin-button${suspended ? '' : ' secondary'}`} type="button" disabled={busy}
      onClick={() => { setConfirming(true); setNotice(null); }}>{suspended ? 'Reactivate customer' : 'Suspend customer'}</button>}
    {state && confirming && <div className="confirm-panel" role="alertdialog" aria-labelledby="customer-access-confirm">
      <p id="customer-access-confirm"><strong>{suspended ? `Reactivate ${customerName}?` : `Suspend ${customerName}?`}</strong>{' '}
        {suspended ? 'Its people can sign in again with their existing access.' : 'Everyone in this organisation loses access to BRI until it is reactivated. Nothing is deleted.'}</p>
      <label className="form-row">Reason (recorded in the history)<input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)}
        placeholder={suspended ? 'For example: renewal signed' : 'For example: contract ended pending renewal'} /></label>
      <div className="admin-form-actions"><button className="admin-button" type="button" disabled={busy} onClick={() => void change()}>{busy ? 'Saving…' : suspended ? 'Reactivate customer' : 'Suspend customer'}</button>
        <button className="admin-button secondary" type="button" disabled={busy} onClick={() => { setConfirming(false); setReason(''); }}>Cancel</button></div>
    </div>}
    {prompt}
    {notice && <p className={notice.tone === 'error' ? 'field-error' : 'field-hint'} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p>}
    {state && state.history.length > 0 && <details className="customer-access-history"><summary>History ({state.history.length})</summary>
      <ul>{state.history.map((h) => <li key={h.at}><span>{formatWhen(h.at)}</span> {h.status === 'suspended' ? 'Suspended' : 'Reactivated'}: {h.reason}</li>)}</ul></details>}
  </section>;
}
