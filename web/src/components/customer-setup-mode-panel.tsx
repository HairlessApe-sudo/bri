'use client';

import { useCallback, useEffect, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { call, formatWhen } from '@/lib/workspace-client';

type SetupMode = { active: boolean; enabled_at: string | null; expires_at: string | null; ended_at: string | null;
  available_until: string | null; can_enable: boolean };

export function remaining(until: string | null, now = Date.now()): string {
  if (!until) return '—';
  const ms = new Date(until).getTime() - now;
  if (ms <= 0) return 'Ended';
  const days = Math.floor(ms / 86_400_000);
  const hours = Math.floor((ms % 86_400_000) / 3_600_000);
  return days > 0 ? `${days} day${days === 1 ? '' : 's'}${hours ? `, ${hours} hour${hours === 1 ? '' : 's'}` : ''}` : `${Math.max(1, hours)} hour${hours === 1 ? '' : 's'}`;
}

// BRS Platform Administration: Organisation Setup Mode for one customer. A temporary customer state, used once,
// ending 90 days after the customer was created at the latest. It gives Black Raven Studios no access to anything.
export function CustomerSetupModePanel({ tenantId, customerName, freshness }: { tenantId: string; customerName: string; freshness?: number }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp(freshness);
  const [state, setState] = useState<SetupMode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const [notice, setNotice] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const path = `platform/customers/${encodeURIComponent(tenantId)}/setup-mode`;
  const load = useCallback(async () => {
    const r = await call<SetupMode>(path);
    if (r.ok && r.data) { setState(r.data); setError(null); } else setError(r.detail);
  }, [path]);
  useEffect(() => { void load(); }, [load]);
  async function change(enabled: boolean) {
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<SetupMode>(path, { method: 'PUT', body: { enabled } }));
      if (!sent) return;
      if (!sent.ok || !sent.data) { setNotice({ tone: 'error', text: sent.detail }); return; }
      setState(sent.data); setConfirmEnd(false);
      setNotice({ tone: 'success', text: enabled ? `Organisation setup mode is active for ${customerName}. The change is in the audit history.`
        : `Organisation setup mode has ended for ${customerName}. It cannot be restarted.` });
    } finally { setBusy(false); }
  }
  const status = !state ? '' : state.active ? 'Active' : state.ended_at ? 'Ended early' : state.enabled_at ? 'Expired' : state.can_enable ? 'Not used' : 'No longer available';
  return <section className="content-panel" id="setup-mode" aria-labelledby="setup-mode-title" data-setup-mode={status}>
    <div className="panel-toolbar"><div><p className="section-kicker">ORGANISATION SETUP</p><h2 id="setup-mode-title">Organisation setup mode</h2></div>
      {state && <span className={`status-pill ${state.active ? 'status-positive' : 'status-neutral'}`}>{status}</span>}</div>
    <p className="field-hint">While active, {customerName}’s eligible administrators set up their organisation without a second approval: structure, ordinary users, roles and role assignments. Administrator changes and changes to an administrator’s own access still need a second administrator. Every change is recorded. Available once, during the first 90 days after the customer was created; it cannot be extended or restarted. It gives Black Raven Studios no access to the customer’s information.</p>
    {error && <p className="field-error" role="alert">{error}</p>}
    {!state && !error && <p className="field-hint" role="status">Loading…</p>}
    {state && <dl className="provenance-grid setup-mode-facts">
      <div><dt>Status</dt><dd>{status}</dd></div>
      <div><dt>Activated</dt><dd>{state.enabled_at ? formatWhen(state.enabled_at) : '—'}</dd></div>
      <div><dt>Ends</dt><dd>{state.ended_at ? `Ended ${formatWhen(state.ended_at)}` : state.expires_at ? formatWhen(state.expires_at) : state.available_until ? `Available until ${formatWhen(state.available_until)}` : '—'}</dd></div>
      <div><dt>Remaining</dt><dd data-setup-remaining>{state.active ? remaining(state.expires_at) : '—'}</dd></div>
    </dl>}
    {state?.can_enable && <button className="admin-button" type="button" disabled={busy} onClick={() => void change(true)}>{busy ? 'Saving…' : 'Activate setup mode'}</button>}
    {state?.active && !confirmEnd && <button className="admin-button secondary" type="button" disabled={busy} onClick={() => setConfirmEnd(true)}>End setup mode now</button>}
    {state?.active && confirmEnd && <div className="confirm-panel" role="alertdialog" aria-labelledby="end-setup-title">
      <p id="end-setup-title"><strong>End organisation setup mode for {customerName} now?</strong> From then on every administrative change needs a second administrator. Setup mode cannot be restarted.</p>
      <div className="admin-form-actions"><button className="admin-button" type="button" disabled={busy} onClick={() => void change(false)}>End setup mode</button>
        <button className="admin-button secondary" type="button" disabled={busy} onClick={() => setConfirmEnd(false)}>Cancel</button></div>
    </div>}
    {prompt}
    {notice && <p className={notice.tone === 'error' ? 'field-error' : 'field-hint'} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p>}
  </section>;
}
