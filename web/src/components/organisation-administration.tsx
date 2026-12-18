'use client';

import { Fragment, createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { PERMISSION_LABELS, call, formatWhen, plainError, unitTree, type Unit } from '@/lib/workspace-client';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

type Person = { principal_id: string; kind: 'administrator' | 'member'; status: string; stage: string; email: string | null;
  first_name: string; last_name: string; invited_at: string | null; last_sign_in_at: string | null; is_self: boolean; eligible: boolean };
type Role = { role_id: string; name: string; permissions: string[]; holders: number };
type Assignment = { principal_id: string; role_id: string; scope_node_id: string };
type People = { people: Person[]; roles: Role[]; assignments: Assignment[] };
type AuditEvent = { event_id: string; at: string; label: string; outcome: string; actor_principal_id: string | null; subject_principal_id: string | null; request_id: string | null };
type Notice = { tone: 'success' | 'error' | 'warning'; text: string } | null;
type Line = { label: string; value: string };
type ChangeRequest = { request_id: string; kind: string; title: string; action?: string; details?: string; before: Line[]; after: Line[]; subject: string | null;
  requested_by: string; requested_by_me: boolean; requested_at: string; expires_at: string; status: string; reviewed_by: string | null;
  decided_at: string | null; rejection_reason: string | null; outcome: string | null; completed_at: string | null; can_decide: boolean; self_change: boolean; about_me: boolean;
  batch_id: string | null; batch_title: string | null; depends_on: string[]; setup_mode: boolean; target: string; proposed: Record<string, unknown> | null };
type Batch = { batch_id: string; title: string; mine: boolean; created_at: string; status: string; submitted_at: string | null };
type Setup = { active: boolean; enabled_at: string | null; expires_at: string | null; ended_at: string | null };
type Approvals = { requests: ChangeRequest[]; can_approve: boolean; eligible_administrators: number; batches: Batch[]; setup: Setup };
type Sent = { status: number; ok: boolean; detail: string; data?: unknown };

const TABS = [['users', 'Users'], ['roles', 'Roles'], ['structure', 'Organisation structure'], ['approvals', 'Approvals'], ['history', 'History']] as const;
const personName = (p?: Person) => (p ? ([p.first_name, p.last_name].filter(Boolean).join(' ') || p.email || 'User') : 'Someone');
// Every administrative change is a request until a second administrator approves it.
export const REQUESTED = 'Request sent. It takes effect after another administrator approves it under Approvals.';
const announce = () => { try { window.dispatchEvent(new Event('bri:approvals-changed')); } catch { /* no window */ } };

// Shared administration state: Organisation Setup Mode (60-minute verification for setup changes) and the batch the
// administrator is preparing (requests are then added to it as drafts).
type Planned = { roles: { role_id: string; name: string }[]; units: Unit[] };
type AdminState = { setup: Setup | null; batch: { id: string; title: string } | null; setBatch: (b: { id: string; title: string } | null) => void; planned: Planned };
const NO_PLAN: Planned = { roles: [], units: [] };
const AdminContext = createContext<AdminState>({ setup: null, batch: null, setBatch: () => undefined, planned: NO_PLAN });
const withBatch = (path: string, batch: AdminState['batch']) => (batch ? `${path}${path.includes('?') ? '&' : '?'}batch=${batch.id}` : path);

function NoticeLine({ notice }: { notice: Notice }) {
  return notice ? <p className={`ws-notice ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p> : null;
}

// Sends one request (or emergency action) with the authenticator step-up, and turns the answer into a notice.
function useRequest(after: () => Promise<void>) {
  const { setup, batch } = useContext(AdminContext);
  // In setup mode the API accepts a verification within 60 minutes for setup changes; anything else is refused (403)
  // and withStepUp then asks for a new code once.
  const { ensureFresh, prompt } = useAuthenticatorStepUp(setup?.active ? 3540 : 840);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  // An administrative change: added to the batch being prepared, if any.
  const req = useCallback((path: string, init: { method?: string; body?: unknown } = {}) => call(withBatch(path, batch), init), [batch]);
  const send = useCallback(async (go: () => Promise<Sent>, success = REQUESTED, conflict?: string, email?: string) => {
    setBusy(true); setNotice(null);
    try {
      const result = await withStepUp(ensureFresh, go);
      if (!result) return false;
      if (!result.ok) { setNotice({ tone: 'error', text: result.status === 409 && conflict && !result.detail ? conflict : result.detail || plainError(result.status) }); return false; }
      const data = (result.data ?? {}) as { status?: string; temporary_password?: string; setup?: string; request_id?: string };
      let text = success;
      if (data.status === 'draft') text = `Added to the batch “${batch?.title ?? ''}”. Submit the batch under Approvals when it is complete.`;
      else if (data.status === 'completed' && data.request_id) text = 'Done. Applied immediately (organisation setup mode) and recorded in the history.';
      if (data.temporary_password) setSecret({ email: email ?? 'the user', password: data.temporary_password });
      let tone: 'success' | 'warning' = 'success';
      if (data.status === 'completed' && data.setup === 'onboarding_email' && data.request_id) {
        const mailed = await sendOnboarding(data.request_id);
        text += ` ${mailed.text}`; if (!mailed.ok) tone = 'warning';
      }
      setNotice({ tone, text }); announce(); await after(); return true;
    } finally { setBusy(false); }
  }, [ensureFresh, after, batch]);
  const secretView = secret ? <TemporaryPassword secret={secret} onClose={() => setSecret(null)} /> : null;
  return { send, req, busy, notice, setNotice, prompt, secretView };
}

export function OrganisationAdministration({ structureEnabled, initialTab = 'users' }: { structureEnabled: boolean; initialTab?: string }) {
  const [tab, setTab] = useState(TABS.some(([id]) => id === initialTab) ? initialTab : 'users');
  const [people, setPeople] = useState<People | null>(null);
  const [units, setUnits] = useState<Unit[]>([]);
  const [awaiting, setAwaiting] = useState(0);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [batch, setBatch] = useState<{ id: string; title: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    const [p, s, a, m] = await Promise.all([call<People>('customer-admin/people'),
      structureEnabled ? call<{ nodes: Unit[] }>('customer-admin/structure') : Promise.resolve(null),
      call<{ awaiting: number }>('customer-admin/approvals/summary'), call<Setup>('customer-admin/setup')]);
    if (!p.ok) { setLoadError(p.detail); return; }
    setLoadError(null); setPeople(p.data);
    if (s?.ok && s.data) setUnits(s.data.nodes);
    if (a.ok && a.data) setAwaiting(a.data.awaiting);
    if (m.ok && m.data) setSetup(m.data);
  }, [structureEnabled]);
  // Roles and units that the batch being prepared will create: usable in its other changes (applied after them).
  const [planned, setPlanned] = useState<Planned>(NO_PLAN);
  useEffect(() => {
    if (!batch) { setPlanned(NO_PLAN); return; }
    const refresh = () => { void call<Approvals>('customer-admin/approvals').then(r => {
      const drafts = (r.ok && r.data ? r.data.requests : []).filter(x => x.batch_id === batch.id && x.status === 'draft' && x.proposed);
      setPlanned({
        roles: drafts.filter(x => x.kind === 'role.save').map(x => ({ role_id: x.target, name: `${String(x.proposed!.name)} (in batch)` })),
        units: drafts.filter(x => x.kind === 'structure.create').map(x => ({ node_id: x.target, node_type: String(x.proposed!.node_type),
          name: `${String(x.proposed!.name)} (in batch)`, parent_node_id: String(x.proposed!.parent_node_id) })),
      });
    }); };
    refresh();
    window.addEventListener('bri:approvals-changed', refresh);
    return () => window.removeEventListener('bri:approvals-changed', refresh);
  }, [batch]);
  const context = useMemo(() => ({ setup, batch, setBatch, planned }), [setup, batch, planned]);
  useEffect(() => { void reload(); }, [reload]);
  const tabs = TABS.filter(([id]) => id !== 'structure' || structureEnabled);

  return <AdminContext.Provider value={context}><div className="ws-page">
    {setup?.active && <SetupBanner setup={setup} onChange={reload} />}
    {batch && <p className="ws-notice info ws-batch-banner" role="status" data-active-batch={batch.title}>
      Preparing the batch <strong>“{batch.title}”</strong>: the changes you request are added to it as drafts. Review and submit it under Approvals.
      <button className="ws-link" type="button" onClick={() => setTab('approvals')}>Review batch</button>
      <button className="ws-link" type="button" onClick={() => setBatch(null)}>Stop adding to the batch</button></p>}
    <div className="ws-tabs" role="tablist" aria-label="Administration">
      {tabs.map(([id, label]) => <button key={id} role="tab" type="button" id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
        className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}
        {id === 'approvals' && awaiting > 0 && <span className="ws-badge" aria-label={`${awaiting} waiting for your decision`}>{awaiting}</span>}</button>)}
    </div>
    {loadError && <p className="ws-notice error" role="alert">{loadError}</p>}
    {!people && !loadError && <p className="ws-muted" role="status">Loading…</p>}
    {people && <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
      {tab === 'users' && <UsersPanel data={people} units={units} onChange={reload} />}
      {tab === 'roles' && <RolesPanel data={people} onChange={reload} />}
      {tab === 'structure' && <StructurePanel units={units} onChange={reload} />}
      {tab === 'approvals' && <ApprovalsPanel onChange={reload} />}
      {tab === 'history' && <HistoryPanel people={people.people} />}
    </div>}
  </div></AdminContext.Provider>;
}

function SetupBanner({ setup, onChange }: { setup: Setup; onChange: () => Promise<void> }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function end() {
    const sent = await withStepUp(ensureFresh, () => call('customer-admin/setup/end', { method: 'POST' }));
    if (sent && !sent.ok) { setError(sent.detail); return; }
    if (sent) { setConfirm(false); await onChange(); }
  }
  return <div className="ws-notice info ws-setup-banner" role="note" data-setup-banner>
    <strong>Organisation setup mode</strong> until {setup.expires_at ? formatWhen(setup.expires_at) : '—'}: structure, users, roles and role assignments take effect immediately, without a second administrator, and are recorded in the history. Administrator changes and changes to your own access still need a second administrator.{' '}
    {!confirm ? <button className="ws-link" type="button" onClick={() => setConfirm(true)}>End setup mode</button>
      : <span> End it now? It cannot be restarted. <button className="ws-link" type="button" onClick={() => void end()}>Yes, end setup mode</button>
        <button className="ws-link" type="button" onClick={() => setConfirm(false)}>Cancel</button></span>}
    {prompt}{error && <span className="ws-notice error" role="alert">{error}</span>}
  </div>;
}

// ---------------------------------------------------------------- users
function UsersPanel({ data, units, onChange }: { data: People; units: Unit[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useState<string | null>(null);
  const roleName = (id: string) => data.roles.find(r => r.role_id === id)?.name ?? 'Role';
  const unitName = (id: string) => units.find(u => u.node_id === id)?.name ?? 'Organisation';
  const eligible = data.people.filter(p => p.eligible).length;
  return <>
    <AddUserForm onDone={onChange} />
    <section className="ws-panel" aria-labelledby="users-title">
      <div className="ws-panel-head"><h2 id="users-title">People</h2><span className="ws-count">{data.people.length}</span></div>
      <p className="ws-muted">Changes to users, administrators and roles need the approval of a second administrator. Your organisation keeps at least two eligible administrator accounts{eligible < 2 ? ' — it currently has fewer, so contact Black Raven Studios support for administrator recovery' : ''}.</p>
      <div className="ws-table-wrap"><table className="ws-table">
        <thead><tr><th>Name</th><th>Type</th><th>Status</th><th>Roles</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data.people.map(person => {
          const assigned = data.assignments.filter(a => a.principal_id === person.principal_id);
          return [<tr key={person.principal_id} data-person={person.email ?? ''}>
            <td><strong>{personName(person)}</strong>{person.is_self && <span className="ws-tag">You</span>}<small className="ws-sub">{person.email}</small></td>
            <td>{person.kind === 'administrator' ? (person.status === 'pending' ? 'Administrator (not yet confirmed)' : 'Administrator') : 'User'}</td>
            <td><span className={`ws-pill tone-${person.stage === 'active' ? 'positive' : person.stage === 'suspended' ? 'warning' : 'pending'}`}>
              {person.stage === 'active' ? 'Active' : person.stage === 'suspended' ? 'Suspended' : 'Invited'}</span></td>
            <td>{assigned.length ? assigned.map(a => <span key={a.role_id + a.scope_node_id} className="ws-chip">{roleName(a.role_id)} · {unitName(a.scope_node_id)}</span>) : <span className="ws-muted">No roles</span>}</td>
            <td><button type="button" className="ws-button secondary small" aria-expanded={open === person.principal_id}
              onClick={() => setOpen(open === person.principal_id ? null : person.principal_id)}>{open === person.principal_id ? 'Close' : 'Manage'}</button></td>
          </tr>,
          open === person.principal_id && <tr key={person.principal_id + '-manage'} className="ws-expand"><td colSpan={5}>
            <ManagePerson person={person} data={data} units={units} assigned={assigned} onChange={onChange} />
          </td></tr>];
        })}</tbody></table></div>
    </section>
  </>;
}

function AddUserForm({ onDone }: { onDone: () => Promise<void> }) {
  const { send, req, busy, notice, setNotice, prompt, secretView } = useRequest(onDone);
  const [form, setForm] = useState({ first_name: '', last_name: '', email: '', method: 'invitation' });
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!form.first_name.trim() || !form.last_name.trim() || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) {
      setNotice({ tone: 'error', text: 'Enter a first name, a last name and a valid email address.' }); return;
    }
    const done = await send(() => req('customer-admin/members', { method: 'POST', body: { ...form, email: form.email.trim() } }),
      `Request sent to add ${form.first_name.trim()} ${form.last_name.trim()}. The account is created when another administrator approves it under Approvals.`,
      undefined, form.email.trim());
    if (done) setForm({ first_name: '', last_name: '', email: '', method: 'invitation' });
  }
  return <section className="ws-panel" aria-labelledby="add-user-title">
    <h2 id="add-user-title">Add a user</h2>
    <p className="ws-muted">New users can sign in once they have set their own password and authenticator. They see only what their roles allow.</p>
    <form className="ws-form ws-grid-4" onSubmit={submit} noValidate>
      <label>First name<input value={form.first_name} maxLength={80} onChange={e => setForm({ ...form, first_name: e.target.value })} /></label>
      <label>Last name<input value={form.last_name} maxLength={80} onChange={e => setForm({ ...form, last_name: e.target.value })} /></label>
      <label>Email address<input type="email" value={form.email} maxLength={254} autoComplete="off" onChange={e => setForm({ ...form, email: e.target.value })} /></label>
      <label>Account setup<select value={form.method} onChange={e => setForm({ ...form, method: e.target.value })}>
        <option value="invitation">Send onboarding email</option><option value="temporary_password">Temporary password</option></select></label>
      <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy}>{busy ? 'Sending…' : 'Request to add user'}</button></div>
    </form>
    {prompt}
    <NoticeLine notice={notice} />
    {secretView}
  </section>;
}

// After an approved account change by email, the website server sends the onboarding email (once, within minutes of the
// approval). The mail server's acceptance is reported as such: arrival in the mailbox cannot be confirmed from here.
export const ONBOARDING_SENT = 'The onboarding email was accepted by the mail server for delivery. Arrival in the mailbox cannot be confirmed: if it has not arrived within a few minutes, ask the user to check their junk mail, or request new sign-in details for them.';
const ONBOARDING_RECOVER = 'The account exists; under Users, request new sign-in details for this user (a new onboarding email or a temporary password).';
async function sendOnboarding(requestId: string): Promise<{ ok: boolean; text: string }> {
  const mailed = await fetch(`/api/customer-admin/approvals/${requestId}/onboarding`, { method: 'POST', credentials: 'same-origin' }).catch(() => null);
  if (mailed?.ok) return { ok: true, text: ONBOARDING_SENT };
  const body = await mailed?.json().catch(() => null) as { outcome?: string; detail?: string } | null;
  const why = body?.outcome === 'not-enabled' ? 'Email onboarding is not available at the moment.'
    : body?.outcome === 'conflict' ? 'This user has already set up their account, so no email was sent.'
    : body?.outcome === 'denied' ? 'The onboarding email for this approval was already sent or is no longer available.'
    : body?.outcome === 'send-failed' ? 'The mail server did not accept the onboarding email.'
    : 'The onboarding email could not be sent.';
  return { ok: false, text: body?.outcome === 'conflict' ? why : `${why} ${ONBOARDING_RECOVER}` };
}

function TemporaryPassword({ secret, onClose }: { secret: { email: string; password: string }; onClose: () => void }) {
  return <div className="ws-secret" role="status">
    <p><strong>Temporary password for {secret.email}</strong></p>
    <p className="ws-mono" data-temporary-password>{secret.password}</p>
    <p className="ws-muted">Shown once. Give it to the user in person or by phone; they choose their own password at first sign-in. BRI does not store it.</p>
    <button className="ws-button secondary small" type="button" onClick={onClose}>I have passed it on</button>
  </div>;
}

function ManagePerson({ person, data, units, assigned, onChange }: { person: Person; data: People; units: Unit[]; assigned: Assignment[]; onChange: () => Promise<void> }) {
  const { send, req, busy, notice, prompt, secretView } = useRequest(onChange);
  const { planned } = useContext(AdminContext);
  const tree = useMemo(() => unitTree([...units, ...planned.units]), [units, planned]);
  const roles = useMemo(() => [...data.roles.map(r => ({ role_id: r.role_id, name: r.name })), ...planned.roles], [data.roles, planned]);
  const [role, setRole] = useState(data.roles[0]?.role_id ?? '');
  const [unit, setUnit] = useState(tree[0]?.node_id ?? '');
  const [confirmSuspend, setConfirmSuspend] = useState(false);
  const id = person.principal_id;
  const admin = person.kind === 'administrator';
  const assign = (role_id: string, scope_node_id: string, value: boolean) =>
    send(() => req('customer-admin/assignments', { method: 'POST', body: { principal_id: id, role_id, scope_node_id, assign: value } }));
  const suspend = () => send(() => call(admin ? `customer-admin/administrators/${id}/suspension` : `customer-admin/members/${id}/suspension`, { method: 'POST' }),
    `${personName(person)} is suspended now and signed out everywhere. Restoring needs the approval of a second administrator.`)
    .then(() => setConfirmSuspend(false));
  return <div className="ws-manage">
    <h3>Roles</h3>
    {person.is_self && <p className="ws-muted">You can request changes to your own roles. Another administrator approves them.</p>}
    {assigned.length > 0 && <ul className="ws-list">{assigned.map(a => <li key={a.role_id + a.scope_node_id}>
      {data.roles.find(r => r.role_id === a.role_id)?.name ?? 'Role'} in {units.find(u => u.node_id === a.scope_node_id)?.name ?? 'Organisation'}
      <button className="ws-link" type="button" disabled={busy} onClick={() => void assign(a.role_id, a.scope_node_id, false)}>Request removal</button></li>)}</ul>}
    {roles.length === 0 ? <p className="ws-muted">Create a role first under Roles.</p> : <div className="ws-form ws-inline">
      <label>Role<select value={role || roles[0]?.role_id} onChange={e => setRole(e.target.value)}>{roles.map(r => <option key={r.role_id} value={r.role_id}>{r.name}</option>)}</select></label>
      <label>In unit<select value={unit} onChange={e => setUnit(e.target.value)}>{tree.map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>
      <button className="ws-button small" type="button" disabled={busy || !(role || roles[0]) || !unit} onClick={() => void assign(role || roles[0].role_id, unit, true)}>Request role</button>
    </div>}
    <p className="ws-muted">A role in a unit also covers its sub-units.</p>
    <h3>Account</h3>
    {!admin && person.stage === 'invited' && person.status === 'active' && <p className="ws-muted" data-invitation-status>
      Invited: this user has not finished setting up their account yet. Setup links expire and work once. If the onboarding
      email did not arrive or the link has expired, request a new onboarding email (the earlier link stops working) or a
      temporary password instead. The user then chooses their own password and sets up their authenticator.</p>}
    <div className="ws-actions">
      {!admin && person.stage === 'invited' && person.status === 'active' && <>
        <button className="ws-button secondary small" type="button" disabled={busy}
          onClick={() => void send(() => req(`customer-admin/members/${id}/credentials`, { method: 'POST', body: { method: 'invitation' } }))}>Request new onboarding email</button>
        <button className="ws-button secondary small" type="button" disabled={busy}
          onClick={() => void send(() => req(`customer-admin/members/${id}/credentials`, { method: 'POST', body: { method: 'temporary_password' } }), REQUESTED, undefined, person.email ?? undefined)}>Request new temporary password</button></>}
      {!admin && person.status === 'active' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => req(`customer-admin/people/${id}/administrator`, { method: 'POST', body: { appoint: true } }))}>Request administrator appointment</button>}
      {admin && person.status !== 'suspended' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => req(`customer-admin/people/${id}/administrator`, { method: 'POST', body: { appoint: false } }))}>
        {person.is_self ? 'Request removal of my administrator authority' : 'Request removal of administrator authority'}</button>}
      {person.status === 'suspended' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => req(`customer-admin/people/${id}/restore`, { method: 'POST', body: { administrator: admin } }))}>Request restoration</button>}
      {!person.is_self && person.status !== 'suspended' && !confirmSuspend && <button className="ws-button danger small" type="button" disabled={busy}
        onClick={() => setConfirmSuspend(true)}>Suspend now</button>}
    </div>
    {confirmSuspend && <div className="ws-confirm" role="alertdialog" aria-labelledby={`suspend-${id}`}>
      <p id={`suspend-${id}`}><strong>Suspend {personName(person)} immediately?</strong> For emergencies such as a lost device or a compromised account. It takes effect at once, without approval{admin ? ', even if fewer than two eligible administrators remain' : ''}. Restoring needs the approval of a second administrator.</p>
      <div className="ws-actions"><button className="ws-button danger small" type="button" disabled={busy} onClick={() => void suspend()}>Suspend now</button>
        <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => setConfirmSuspend(false)}>Cancel</button></div>
    </div>}
    {prompt}
    <NoticeLine notice={notice} />
    {secretView}
  </div>;
}

// ---------------------------------------------------------------- roles
function RolesPanel({ data, onChange }: { data: People; onChange: () => Promise<void> }) {
  const [editing, setEditing] = useState<Role | 'new' | null>(data.roles.length ? null : 'new');
  return <>
    <section className="ws-panel" aria-labelledby="roles-title">
      <div className="ws-panel-head"><h2 id="roles-title">Roles</h2>
        <button className="ws-button small" type="button" onClick={() => setEditing('new')}>New role</button></div>
      <p className="ws-muted">A role is a set of permissions. Give it to users in a unit under Users. Administrators manage the organisation; they only see knowledge through roles like everyone else. New roles and changes to roles take effect after approval by a second administrator.</p>
      {data.roles.length === 0 ? <p className="ws-empty">No roles yet. Request the first role, for example “Knowledge reader” or “Knowledge editor”.</p>
        : <div className="ws-table-wrap"><table className="ws-table"><thead><tr><th>Role</th><th>Permissions</th><th>Holders</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{data.roles.map(role => <tr key={role.role_id}><td><strong>{role.name}</strong></td>
            <td>{role.permissions.map(p => <span key={p} className="ws-chip">{PERMISSION_LABELS[p]?.label ?? p}</span>)}</td>
            <td>{role.holders}</td><td><button className="ws-button secondary small" type="button" onClick={() => setEditing(role)}>Edit</button></td></tr>)}</tbody></table></div>}
    </section>
    {editing && <RoleEditor role={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onChange={onChange} />}
  </>;
}

function RoleEditor({ role, onClose, onChange }: { role: Role | null; onClose: () => void; onChange: () => Promise<void> }) {
  const { send, req, busy, notice, setNotice, prompt } = useRequest(onChange);
  const [name, setName] = useState(role?.name ?? '');
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? ['knowledge:read']);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setNotice({ tone: 'error', text: 'Enter a name for the role.' }); return; }
    await send(() => req(role ? `customer-admin/roles/${role.role_id}` : 'customer-admin/roles',
      { method: role ? 'PUT' : 'POST', body: { name: name.trim(), permissions: [...permissions].sort() } }));
  }
  return <section className="ws-panel" aria-labelledby="role-editor-title">
    <h2 id="role-editor-title">{role ? `Edit ${role.name}` : 'New role'}</h2>
    <form className="ws-form" onSubmit={save} noValidate>
      <label>Role name<input value={name} maxLength={80} onChange={e => setName(e.target.value)} placeholder="For example: Knowledge editor" /></label>
      <fieldset className="ws-checks"><legend>Permissions</legend>
        {Object.entries(PERMISSION_LABELS).map(([key, { label, hint }]) => <label key={key} className="ws-check">
          <input type="checkbox" checked={permissions.includes(key)} onChange={e => setPermissions(e.target.checked ? [...permissions, key] : permissions.filter(p => p !== key))} />
          <span><strong>{label}</strong><small>{hint}</small></span></label>)}
      </fieldset>
      <div className="ws-actions">
        <button className="ws-button" type="submit" disabled={busy}>{busy ? 'Sending…' : 'Request this role'}</button>
        <button className="ws-button secondary" type="button" onClick={onClose} disabled={busy}>Close</button>
        {role && <button className="ws-button danger" type="button" disabled={busy}
          onClick={() => void send(() => req(`customer-admin/roles/${role.role_id}`, { method: 'DELETE' }))}>Request deletion</button>}
      </div>
    </form>
    {prompt}
    <NoticeLine notice={notice} />
  </section>;
}

// ---------------------------------------------------------------- structure
function StructurePanel({ units, onChange }: { units: Unit[]; onChange: () => Promise<void> }) {
  const { planned } = useContext(AdminContext);
  const plannedIds = useMemo(() => new Set(planned.units.map(u => u.node_id)), [planned]);
  const tree = useMemo(() => unitTree([...units, ...planned.units]), [units, planned]);
  const [editing, setEditing] = useState<{ node?: Unit; parent?: string } | null>(null);
  const { send, req, busy, notice, setNotice, prompt } = useRequest(onChange);
  return <section className="ws-panel" aria-labelledby="structure-title">
    <div className="ws-panel-head"><h2 id="structure-title">Organisation structure</h2></div>
    <p className="ws-muted">Departments and teams decide where knowledge belongs and where roles apply. Changes take effect after approval by a second administrator.</p>
    <ul className="ws-tree">{tree.map(node => <li key={node.node_id} style={{ paddingLeft: `${node.depth * 22}px` }} data-unit={node.name}>
      <span className={`ws-unit-type type-${node.node_type}`}>{node.parent_node_id ? (node.node_type === 'team' ? 'Team' : node.node_type === 'department' ? 'Department' : 'Unit') : 'Organisation'}</span>
      <strong>{node.name}</strong>
      <span className="ws-tree-actions">
        <button className="ws-link" type="button" onClick={() => setEditing({ parent: node.node_id })}>Add unit</button>
        {!plannedIds.has(node.node_id) && <button className="ws-link" type="button" onClick={() => setEditing({ node })}>{node.parent_node_id ? 'Edit' : 'Rename'}</button>}
        {node.parent_node_id && !plannedIds.has(node.node_id) && <button className="ws-link danger" type="button" disabled={busy}
          onClick={() => void send(() => req(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'DELETE' }))}>Remove</button>}
      </span></li>)}</ul>
    {prompt}
    <NoticeLine notice={notice} />
    {editing && <UnitEditor tree={tree} node={editing.node} parent={editing.parent} onClose={() => setEditing(null)} onChange={onChange}
      onRequested={text => { setEditing(null); setNotice({ tone: 'success', text }); }} />}
  </section>;
}

function UnitEditor({ tree, node, parent, onClose, onChange, onRequested }: { tree: (Unit & { depth: number })[]; node?: Unit; parent?: string; onClose: () => void; onChange: () => Promise<void>; onRequested: (text: string) => void }) {
  const root = !!node && !node.parent_node_id;
  const { send, req, busy, notice, setNotice, prompt } = useRequest(onChange);
  const { batch } = useContext(AdminContext);
  const [name, setName] = useState(node?.name ?? '');
  const [type, setType] = useState(node?.node_type && node.node_type !== 'root' && !root ? node.node_type : 'department');
  const [parentId, setParentId] = useState(node?.parent_node_id ?? parent ?? tree[0]?.node_id ?? '');
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setNotice({ tone: 'error', text: 'Enter a name.' }); return; }
    const body = { name: name.trim(), node_type: root ? 'unit' : type, parent_node_id: root ? node!.node_id : parentId };
    let state = '';
    if (await send(async () => {
      const r = await (node ? req(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'PUT', body })
        : req('customer-admin/structure', { method: 'POST', body }));
      state = (r.data as { status?: string } | undefined)?.status ?? '';
      return r;
    })) onRequested(state === 'draft' ? `Added to the batch “${batch?.title ?? ''}”. Submit the batch under Approvals when it is complete.`
      : state === 'completed' ? 'Done. Applied immediately (organisation setup mode) and recorded in the history.' : REQUESTED);
  }
  return <form className="ws-form ws-subform" onSubmit={save} noValidate aria-label={node ? 'Edit unit' : 'Add unit'}>
    <h3>{node ? `Edit ${node.name}` : 'Add a unit'}</h3>
    <label>Name<input value={name} maxLength={120} onChange={e => setName(e.target.value)} autoFocus /></label>
    {!root && <label>Type<select value={type} onChange={e => setType(e.target.value)}><option value="department">Department</option><option value="team">Team</option><option value="unit">Other unit</option></select></label>}
    {!root && <label>Part of<select value={parentId} onChange={e => setParentId(e.target.value)}>
      {tree.filter(u => u.node_id !== node?.node_id).map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>}
    {prompt}
    <NoticeLine notice={notice} />
    <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy}>{busy ? 'Sending…' : 'Request change'}</button>
      <button className="ws-button secondary" type="button" onClick={onClose}>Cancel</button></div>
  </form>;
}

// ---------------------------------------------------------------- approvals
const STATUS: Record<string, [string, string]> = {
  draft: ['Draft (not submitted)', 'neutral'],
  pending: ['Waiting for approval', 'pending'], approved: ['Approved, being applied', 'pending'], completed: ['Approved and applied', 'positive'],
  rejected: ['Rejected', 'warning'], failed: ['Not applied', 'warning'], withdrawn: ['Withdrawn', 'neutral'], expired: ['Expired', 'neutral'],
};

type Selected = { request_id: string; status: string; setup?: string; temporary_password?: string };

function ApprovalsPanel({ onChange }: { onChange: () => Promise<void> }) {
  const { batch, setBatch } = useContext(AdminContext);
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [data, setData] = useState<Approvals | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [secrets, setSecrets] = useState<{ email: string; password: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const load = useCallback(async () => {
    const r = await call<Approvals>('customer-admin/approvals');
    if (r.ok && r.data) { setData(r.data); setError(null); } else setError(r.detail);
  }, []);
  useEffect(() => { void load(); }, [load]);
  const refresh = useCallback(async () => { await Promise.all([load(), onChange()]); }, [load, onChange]);
  async function act(go: () => Promise<Sent>, done: (data: unknown) => string) {
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, go);
      if (!sent) return null;
      if (!sent.ok) { setNotice({ tone: 'error', text: sent.detail }); return null; }
      setNotice({ tone: 'success', text: done(sent.data) }); announce(); await refresh(); return sent.data;
    } finally { setBusy(false); }
  }
  async function startBatch(event: React.FormEvent) {
    event.preventDefault();
    if (!title.trim()) { setNotice({ tone: 'error', text: 'Give the batch a short name, for example “Finance department set-up”.' }); return; }
    const created = await act(() => call('customer-admin/batches', { method: 'POST', body: { title: title.trim() } }),
      () => `Batch “${title.trim()}” started. Request the changes under Users, Roles and Organisation structure; they are added to this batch.`) as { batch_id?: string } | null;
    if (created?.batch_id) { setBatch({ id: created.batch_id, title: title.trim() }); setTitle(''); }
  }
  async function approveSelected() {
    const ids = selected;
    const userOf = (id: string) => {
      const item = data?.requests.find(r => r.request_id === id);
      return item?.after.find(l => l.label === 'User')?.value.match(/\(([^)]+)\)$/)?.[1] ?? item?.subject ?? 'the user';
    };
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call('customer-admin/approvals/approve', { method: 'POST', body: { request_ids: ids } }));
      if (!sent) return;
      if (!sent.ok) { setNotice({ tone: 'error', text: sent.detail }); return; }
      const rows = ((sent.data as { results?: Selected[] })?.results ?? []);
      const applied = rows.filter(r => r.status === 'completed').length;
      const failed = rows.filter(r => r.status === 'failed').length;
      const waiting = rows.filter(r => r.status === 'pending').length;
      // Account changes in the selection: the same onboarding email or one-time temporary password as a single approval.
      const mail: string[] = [];
      let mailFailed = false;
      for (const row of rows.filter(r => r.status === 'completed' && r.setup === 'onboarding_email')) {
        const mailed = await sendOnboarding(row.request_id);
        mail.push(`${userOf(row.request_id)}: ${mailed.text}`); mailFailed ||= !mailed.ok;
      }
      setSecrets(rows.filter(r => r.temporary_password).map(r => ({ email: userOf(r.request_id), password: r.temporary_password as string })));
      const summary = [`${applied} applied`, failed ? `${failed} not applied (see each request)` : '', waiting ? `${waiting} still waiting: select them together with the changes they depend on` : '']
        .filter(Boolean).join('; ') + '.';
      setNotice({ tone: failed || mailFailed ? 'warning' : 'success', text: [summary, ...mail].join(' ') });
      setSelected([]); announce(); await refresh();
    } finally { setBusy(false); }
  }
  if (error) return <p className="ws-notice error" role="alert">{error}</p>;
  if (!data) return <p className="ws-muted" role="status">Loading…</p>;
  const open = data.requests.filter(r => r.status === 'pending');
  const mine = open.filter(r => r.requested_by_me);
  const toDecide = open.filter(r => r.can_decide);
  const others = open.filter(r => !r.requested_by_me && !r.can_decide);
  const done = data.requests.filter(r => r.status !== 'pending' && r.status !== 'draft');
  const drafts = data.batches.filter(b => b.mine && b.status === 'draft');
  const toggle = (id: string) => setSelected(selected.includes(id) ? selected.filter(x => x !== id) : [...selected, id]);
  return <>
    <section className="ws-panel" aria-labelledby="approvals-title">
      <h2 id="approvals-title">Approvals</h2>
      <p className="ws-muted">Administrative changes need two administrator accounts: one requests, another approves. Nothing changes until a request is approved; BRI checks everything again at that moment. Suspending someone in an emergency takes effect immediately.</p>
      {!data.can_approve && <p className="ws-notice warning" role="note">You cannot approve requests yet: only confirmed, eligible administrator accounts can approve.</p>}
      {!batch && <form className="ws-form ws-inline" onSubmit={startBatch} noValidate aria-label="Start a batch">
        <label>Prepare several changes as one batch<input value={title} maxLength={120} placeholder="Batch name, for example “Finance department set-up”" onChange={e => setTitle(e.target.value)} /></label>
        <button className="ws-button secondary small" type="submit" disabled={busy}>Start a batch</button></form>}
      {prompt}
      <NoticeLine notice={notice} />
      {secrets[0] && <TemporaryPassword secret={secrets[0]} onClose={() => setSecrets(secrets.slice(1))} />}
    </section>
    {drafts.map(b => {
      const items = data.requests.filter(r => r.batch_id === b.batch_id && r.status === 'draft');
      return <section key={b.batch_id} className="ws-panel" aria-label={`Batch ${b.title}`} data-batch={b.title}>
        <div className="ws-panel-head"><h2>Batch in preparation: {b.title}</h2><span className="ws-count">{items.length}</span></div>
        <p className="ws-muted">Only you can see this batch until you submit it. Changes that depend on each other (for example a role and its assignment) are applied together, in a safe order.</p>
        {items.length === 0 ? <p className="ws-empty">No changes yet. Request changes under Users, Roles and Organisation structure while this batch is active.</p>
          : <ul className="ws-requests">{items.map(r => <RequestCard key={r.request_id} item={r} onChange={refresh} />)}</ul>}
        <div className="ws-actions">
          {batch?.id !== b.batch_id && <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => setBatch({ id: b.batch_id, title: b.title })}>Add changes to this batch</button>}
          <button className="ws-button small" type="button" disabled={busy || items.length === 0}
            onClick={() => void act(() => call(`customer-admin/batches/${b.batch_id}/submit`, { method: 'POST' }),
              raw => { if (batch?.id === b.batch_id) setBatch(null); return `Batch “${b.title}” submitted: ${(raw as { changes?: number })?.changes ?? items.length} changes wait for another administrator.`; })}>Submit batch for approval</button>
          <button className="ws-button danger small" type="button" disabled={busy}
            onClick={() => void act(() => call(`customer-admin/batches/${b.batch_id}/withdraw`, { method: 'POST' }),
              () => { if (batch?.id === b.batch_id) setBatch(null); return `Batch “${b.title}” discarded. Nothing was changed.`; })}>Discard batch</button>
        </div>
      </section>;
    })}
    <section className="ws-panel" aria-labelledby="waiting-for-your-decision">
      <div className="ws-panel-head"><h2 id="waiting-for-your-decision">Waiting for your decision</h2><span className="ws-count">{toDecide.length}</span></div>
      {toDecide.length === 0 ? <p className="ws-empty">Nothing is waiting for your decision.</p> : <>
        <div className="ws-actions ws-select-bar">
          <button className="ws-link" type="button" onClick={() => setSelected(selected.length === toDecide.length ? [] : toDecide.map(r => r.request_id))}>
            {selected.length === toDecide.length ? 'Clear selection' : 'Select all'}</button>
          <button className="ws-button small" type="button" disabled={busy || selected.length === 0} onClick={() => void approveSelected()}>
            {busy ? 'Working…' : `Approve selected (${selected.length})`}</button>
          <span className="ws-muted">Or decide each request on its own below.</span>
        </div>
        <ul className="ws-requests">{toDecide.map(r => <RequestCard key={r.request_id} item={r} onChange={refresh}
          selected={selected.includes(r.request_id)} onSelect={() => toggle(r.request_id)} />)}</ul></>}
    </section>
    <RequestList title="Your requests" empty="You have no open requests." items={mine} onChange={refresh} />
    {others.length > 0 && <RequestList title="Waiting for another administrator" empty="" items={others} onChange={refresh} />}
    <RequestList title="Completed, rejected and other requests" empty="No earlier requests." items={done} onChange={refresh} />
  </>;
}

function RequestList({ title, empty, items, onChange }: { title: string; empty: string; items: ChangeRequest[]; onChange: () => Promise<void> }) {
  const id = title.toLowerCase().replace(/[^a-z]+/g, '-');
  return <section className="ws-panel" aria-labelledby={id}>
    <div className="ws-panel-head"><h2 id={id}>{title}</h2><span className="ws-count">{items.length}</span></div>
    {items.length === 0 ? <p className="ws-empty">{empty}</p> : <ul className="ws-requests">{items.map(r => <RequestCard key={r.request_id} item={r} onChange={onChange} />)}</ul>}
  </section>;
}

function RequestCard({ item, onChange, selected, onSelect }: { item: ChangeRequest; onChange: () => Promise<void>; selected?: boolean; onSelect?: () => void }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  const [label, tone] = STATUS[item.status] ?? [item.status, 'neutral'];
  async function decide(approve: boolean) {
    if (!approve && !reason.trim()) { setNotice({ tone: 'error', text: 'Give a reason for the rejection.' }); return; }
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<{ status: string; outcome: string | null; setup?: string; temporary_password?: string }>(
        `customer-admin/approvals/${item.request_id}/${approve ? 'approve' : 'reject'}`, { method: 'POST', body: approve ? undefined : { reason: reason.trim() } }));
      if (!sent) return;
      if (!sent.ok || !sent.data) { setNotice({ tone: 'error', text: sent.detail }); return; }
      const result = sent.data;
      if (result.temporary_password) {
        const email = item.after.find(l => l.label === 'User')?.value.match(/\(([^)]+)\)$/)?.[1] ?? item.subject ?? 'the user';
        setSecret({ email, password: result.temporary_password });
      }
      let text = result.status === 'completed' ? 'Approved and applied.' : result.status === 'rejected' ? 'Rejected. Nothing was changed.' : result.outcome ?? 'Not applied.';
      let mailFailed = false;
      if (result.status === 'completed' && result.setup === 'onboarding_email') {
        const mailed = await sendOnboarding(item.request_id);
        text += ` ${mailed.text}`; mailFailed = !mailed.ok;
      }
      setNotice({ tone: result.status === 'failed' ? 'error' : mailFailed ? 'warning' : 'success', text });
      if (result.status === 'completed' && item.about_me) {
        // A change to one's own access ends one's own sessions (security rule): continue with a new sign-in.
        try { await createSupabaseBrowserClient().auth.signOut({ scope: 'local' }); } catch { /* the sign-in page opens anyway */ }
        window.location.assign('/login?reason=own-access-changed');
        return;
      }
      announce(); if (!result.temporary_password) await onChange();
    } finally { setBusy(false); }
  }
  async function withdraw() {
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call(`customer-admin/approvals/${item.request_id}/withdraw`, { method: 'POST' }));
      if (sent && !sent.ok) { setNotice({ tone: 'error', text: sent.detail }); return; }
      if (sent) { announce(); await onChange(); }
    } finally { setBusy(false); }
  }
  return <li className="ws-request" data-request={item.title}>
    <div className="ws-request-head">
      {onSelect && <input type="checkbox" className="ws-select" checked={!!selected} onChange={onSelect} aria-label={`Select: ${item.title}`} />}
      <div className="ws-request-title"><strong>{item.title}</strong>{item.self_change && <span className="ws-tag">Own account</span>}
        {item.batch_title && <span className="ws-tag">Batch: {item.batch_title}</span>}
        {item.setup_mode && <span className="ws-tag">Setup mode</span>}
        {item.depends_on.length > 0 && <span className="ws-tag" title="Applied together with the changes it depends on">Depends on {item.depends_on.length} other change{item.depends_on.length === 1 ? '' : 's'}</span>}
        <small className="ws-sub">Requested by {item.requested_by_me ? 'you' : item.requested_by} · {formatWhen(item.requested_at)}</small></div>
      <span className={`ws-pill tone-${tone}`}>{label}</span>
    </div>
    <div className="ws-compare">
      <div><h4>Now</h4><dl>{item.before.map(l => <div key={l.label + l.value}><dt>{l.label}</dt><dd>{l.value}</dd></div>)}</dl></div>
      <div><h4>After approval</h4><dl>{item.after.map(l => <div key={l.label + l.value}><dt>{l.label}</dt><dd>{l.value}</dd></div>)}</dl></div>
    </div>
    {item.reviewed_by && <p className="ws-muted">{item.status === 'rejected' ? 'Rejected' : 'Decided'} by {item.reviewed_by}{item.decided_at ? ` · ${formatWhen(item.decided_at)}` : ''}</p>}
    {item.rejection_reason && <p className="ws-reason"><strong>Reason:</strong> {item.rejection_reason}</p>}
    {item.outcome && item.status !== 'pending' && item.status !== 'rejected' && <p className="ws-muted">{item.outcome}</p>}
    {item.status === 'pending' && item.requested_by_me && <p className="ws-muted">Another administrator must approve this. You cannot approve your own request.</p>}
    {item.can_decide && item.about_me && <p className="ws-notice warning" role="note">This changes your own access. After approving, you sign in again so the change applies.</p>}
    {item.can_decide && !rejecting && <div className="ws-actions">
      <button className="ws-button small" type="button" disabled={busy} onClick={() => void decide(true)}>{busy ? 'Working…' : 'Approve'}</button>
      <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => setRejecting(true)}>Reject</button></div>}
    {item.can_decide && rejecting && <div className="ws-form">
      <label>Reason for the rejection<textarea rows={2} maxLength={500} value={reason} onChange={e => setReason(e.target.value)} /></label>
      <div className="ws-actions"><button className="ws-button danger small" type="button" disabled={busy} onClick={() => void decide(false)}>Reject request</button>
        <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => setRejecting(false)}>Cancel</button></div></div>}
    {item.status === 'pending' && item.requested_by_me && <div className="ws-actions">
      <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => void withdraw()}>Withdraw request</button></div>}
    {item.status === 'draft' && <div className="ws-actions">
      <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => void withdraw()}>Remove from batch</button></div>}
    {prompt}
    <NoticeLine notice={notice} />
    {secret && <TemporaryPassword secret={secret} onClose={() => { setSecret(null); void onChange(); }} />}
  </li>;
}

// ---------------------------------------------------------------- history
// History rows: one per administrative request (with its whole course) plus the events that have no request (emergency
// suspension, modules and setup mode set by Black Raven Studios, confirmations). Roles and units are named as they were
// when the request was made; people by their current name.
const HISTORY_STATUS: Record<string, [string, string]> = {
  pending: ['Pending', 'pending'], approved: ['Approved', 'pending'], completed: ['Applied', 'positive'], rejected: ['Rejected', 'warning'],
  failed: ['Not applied', 'warning'], withdrawn: ['Withdrawn', 'neutral'], expired: ['Expired', 'neutral'],
};
type HistoryRow = { key: string; at: string; who: string; action: string; details: string; status: [string, string] | null; request?: ChangeRequest };

function HistoryPanel({ people }: { people: Person[] }) {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [requests, setRequests] = useState<ChangeRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    void Promise.all([call<{ events: AuditEvent[] }>('customer-admin/audit'), call<Approvals>('customer-admin/approvals')]).then(([a, r]) => {
      if (!a.ok || !a.data) { setError(a.detail); return; }
      if (!r.ok || !r.data) { setError(r.detail); return; }
      setEvents(a.data.events); setRequests(r.data.requests);
    });
  }, []);
  const who = (id: string | null) => (id ? personName(people.find(p => p.principal_id === id)) : '—');
  const rows: HistoryRow[] = useMemo(() => {
    if (!events || !requests) return [];
    const fromRequests = requests.filter(r => r.status !== 'draft').map(r => ({
      key: r.request_id, at: r.requested_at, who: r.requested_by, action: r.action || r.title, details: r.details || r.subject || '',
      status: r.setup_mode && r.status === 'completed' ? ['Applied (setup mode)', 'positive'] as [string, string] : HISTORY_STATUS[r.status] ?? [r.status, 'neutral'],
      request: r }));
    const known = new Set(requests.map(r => r.request_id));
    const standalone = events.filter(e => !e.request_id || !known.has(e.request_id)).filter(e => !e.request_id).map(e => ({
      key: e.event_id, at: e.at, who: e.label.includes('Black Raven Studios') ? 'Black Raven Studios' : who(e.actor_principal_id),
      action: e.label, details: e.subject_principal_id ? who(e.subject_principal_id) : '', status: null }));
    return [...fromRequests, ...standalone].sort((x, y) => (x.at < y.at ? 1 : x.at > y.at ? -1 : 0));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [events, requests, people]);
  const titleOf = (id: string) => requests?.find(r => r.request_id === id)?.title ?? 'another change';
  return <section className="ws-panel" aria-labelledby="history-title">
    <h2 id="history-title">Administrative history</h2>
    <p className="ws-muted">Requests, approvals and changes to users, administrators, roles, structure and modules of your organisation. Select a row for its full course. Knowledge has its own history on each record.</p>
    {error && <p className="ws-notice error" role="alert">{error}</p>}
    {!events && !error && <p className="ws-muted">Loading…</p>}
    {events && requests && (rows.length === 0 ? <p className="ws-empty">No administrative changes yet.</p>
      : <div className="ws-table-wrap"><table className="ws-table audit-table history-table"><thead><tr><th>Date and time</th><th>Administrator</th><th>Action</th><th>Details</th><th>Status</th></tr></thead>
        <tbody>{rows.map(row => <Fragment key={row.key}>
          <tr data-history={row.action} aria-expanded={row.request ? open === row.key : undefined}>
            <td>{formatWhen(row.at)}</td><td>{row.who}</td>
            <td>{row.request ? <button className="ws-link" type="button" aria-expanded={open === row.key} aria-controls={`history-${row.key}`}
              onClick={() => setOpen(open === row.key ? null : row.key)}>{row.action}</button> : row.action}</td>
            <td>{row.details || '—'}</td>
            <td>{row.status ? <span className={`ws-pill tone-${row.status[1]}`}>{row.status[0]}</span> : <span className="ws-muted">Recorded</span>}</td></tr>
          {row.request && open === row.key && <tr className="history-detail" id={`history-${row.key}`}><td colSpan={5}>
            <HistoryDetail item={row.request} titleOf={titleOf} events={events.filter(e => e.request_id === row.key)} who={who} /></td></tr>}
        </Fragment>)}</tbody></table></div>)}
  </section>;
}

function HistoryDetail({ item, titleOf, events, who }: { item: ChangeRequest; titleOf: (id: string) => string; events: AuditEvent[]; who: (id: string | null) => string }) {
  const lines = (list: Line[]) => list.length ? <dl>{list.map((l, i) => <div key={i}><dt>{l.label}</dt><dd>{l.value}</dd></div>)}</dl> : <p className="ws-muted">—</p>;
  const applied = item.status === 'completed';
  return <div className="history-course" data-history-detail={item.request_id}>
    <p><strong>{item.title}</strong></p>
    <div className={`ws-compare${applied ? ' three' : ''}`}>
      <div><h4>Original</h4>{lines(item.before)}</div>
      <div><h4>Proposed</h4>{lines(item.after)}</div>
      {applied && <div><h4>Applied</h4>{lines(item.after)}</div>}
    </div>
    <dl className="history-facts">
      <dt>Requested</dt><dd>{formatWhen(item.requested_at)} by {item.requested_by}</dd>
      {item.setup_mode && <><dt>Approval</dt><dd>Not needed: applied during organisation setup mode</dd></>}
      {item.reviewed_by && item.decided_at && <><dt>{item.status === 'rejected' ? 'Rejected' : 'Approved'}</dt><dd>{formatWhen(item.decided_at)} by {item.reviewed_by}</dd></>}
      {item.status === 'withdrawn' && <><dt>Withdrawn</dt><dd>{item.completed_at ? formatWhen(item.completed_at) : '—'} by {item.requested_by}</dd></>}
      {item.status === 'expired' && <><dt>Expired</dt><dd>{item.completed_at ? formatWhen(item.completed_at) : formatWhen(item.expires_at)} without a decision</dd></>}
      {item.rejection_reason && <><dt>Reason</dt><dd>{item.rejection_reason}</dd></>}
      {(applied || item.status === 'failed') && item.completed_at && <><dt>{applied ? 'Applied' : 'Not applied'}</dt><dd>{formatWhen(item.completed_at)}</dd></>}
      {item.outcome && <><dt>Outcome</dt><dd>{item.outcome}</dd></>}
      {item.batch_title && <><dt>Batch</dt><dd>{item.batch_title}</dd></>}
      {item.depends_on.length > 0 && <><dt>Depends on</dt><dd>{item.depends_on.map(titleOf).join('; ')}</dd></>}
    </dl>
    {events.length > 0 && <><h4 className="history-events-title">Recorded events</h4><ul className="history-events">{events.map(e => <li key={e.event_id}>
      <span className="ws-muted">{formatWhen(e.at)}</span> {e.label}{e.actor_principal_id ? ` · ${e.label.includes('Black Raven Studios') ? 'Black Raven Studios' : who(e.actor_principal_id)}` : ''}</li>)}</ul></>}
  </div>;
}
