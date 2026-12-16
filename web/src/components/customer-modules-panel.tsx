'use client';

import { useCallback, useEffect, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { call, formatWhen } from '@/lib/workspace-client';

type ModuleRow = { module: string; enabled: boolean; changed_at: string | null };
const CATALOGUE: Record<string, { name: string; description: string }> = {
  knowledge: { name: 'Knowledge library', description: 'Create, review, publish and find the organisation’s knowledge, including document upload.' },
  ai: { name: 'BRI AI', description: 'Questions answered from the organisation’s published knowledge, with sources.' },
};

// BRS enables optional modules per customer. Account management, users, roles and structure are always available.
// Enabling a module gives Black Raven Studios no access to the customer's information.
export function CustomerModulesPanel({ tenantId, customerName, freshness }: { tenantId: string; customerName: string; freshness?: number }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp(freshness);
  const [rows, setRows] = useState<ModuleRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const load = useCallback(async () => {
    const r = await call<{ modules: ModuleRow[] }>(`platform/customers/${encodeURIComponent(tenantId)}/modules`);
    if (r.ok && r.data) { setRows(r.data.modules); setError(null); } else setError(r.detail);
  }, [tenantId]);
  useEffect(() => { void load(); }, [load]);
  async function toggle(row: ModuleRow) {
    setBusy(row.module); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<ModuleRow>(`platform/customers/${encodeURIComponent(tenantId)}/modules/${row.module}`,
        { method: 'PUT', body: { enabled: !row.enabled } }));
      if (!sent) return;
      if (!sent.ok) { setNotice({ tone: 'error', text: sent.detail }); return; }
      setNotice({ tone: 'success', text: `${CATALOGUE[row.module]?.name ?? row.module} ${row.enabled ? 'disabled' : 'enabled'} for ${customerName}. The change is in the audit history.` });
      await load();
    } finally { setBusy(null); }
  }
  return <section className="content-panel" id="modules" aria-labelledby="modules-title">
    <div className="panel-toolbar"><div><p className="section-kicker">MODULES</p><h2 id="modules-title">Modules</h2></div></div>
    <p className="field-hint">Optional modules for {customerName}. New customers start with optional modules off. Account management, users, roles and the organisation structure are always available. Enabling a module does not give Black Raven Studios access to the customer’s information.</p>
    {error && <p className="field-error" role="alert">{error}</p>}
    {!rows && !error && <p className="field-hint" role="status">Loading…</p>}
    {rows && <div className="table-wrap"><table className="module-table">
      <thead><tr><th>Module</th><th>Status</th><th>Last change</th><th><span className="sr-only">Action</span></th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.module} data-module-row={row.module}>
        <td><strong>{CATALOGUE[row.module]?.name ?? row.module}</strong><small className="cell-note">{CATALOGUE[row.module]?.description}</small></td>
        <td><span className={`status-pill ${row.enabled ? 'status-positive' : 'status-neutral'}`}>{row.enabled ? 'Enabled' : 'Disabled'}</span></td>
        <td>{row.changed_at ? formatWhen(row.changed_at) : '—'}</td>
        <td><button className={`admin-button ${row.enabled ? 'secondary' : ''}`} type="button" disabled={busy !== null} onClick={() => void toggle(row)}>
          {busy === row.module ? 'Saving…' : row.enabled ? 'Disable' : 'Enable'}</button></td></tr>)}</tbody></table></div>}
    {prompt}
    {notice && <p className={notice.tone === 'error' ? 'field-error' : 'field-hint'} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p>}
  </section>;
}
