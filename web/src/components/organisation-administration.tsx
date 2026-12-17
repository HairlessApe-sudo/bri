'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { PERMISSION_LABELS, call, formatWhen, plainError, unitTree, type Unit } from '@/lib/workspace-client';
import { createSupabaseBrowserClient } from '@/lib/supabase/browser';

type Person = { principal_id: string; kind: 'administrator' | 'member'; status: string; stage: string; email: string | null;
  first_name: string; last_name: string; invited_at: string | null; last_sign_in_at: string | null; is_self: boolean; eligible: boolean };
type Role = { role_id: string; name: string; permissions: string[]; holders: number };
type Assignment = { principal_id: string; role_id: string; scope_node_id: string };
type People = { people: Person[]; roles: Role[]; assignments: Assignment[] };
type AuditEvent = { event_id: string; at: string; label: string; outcome: string; actor_principal_id: string | null; subject_principal_id: string | null; request_id: string | null };
type Notice = { tone: 'success' | 'error'; text: string } | null;
type Line = { label: string; value: string };
type ChangeRequest = { request_id: string; kind: string; title: string; before: Line[]; after: Line[]; subject: string | null;
  requested_by: string; requested_by_me: boolean; requested_at: string; expires_at: string; status: string; reviewed_by: string | null;
  decided_at: string | null; rejection_reason: string | null; outcome: string | null; completed_at: string | null; can_decide: boolean; self_change: boolean; about_me: boolean };
type Approvals = { requests: ChangeRequest[]; can_approve: boolean; eligible_administrators: number };
type Sent = { status: number; ok: boolean; detail: string; data?: unknown };

const TABS = [['users', 'Users'], ['roles', 'Roles'], ['structure', 'Organisation structure'], ['approvals', 'Approvals'], ['history', 'History']] as const;
const personName = (p?: Person) => (p ? ([p.first_name, p.last_name].filter(Boolean).join(' ') || p.email || 'User') : 'Someone');
// Every administrative change is a request until a second administrator approves it.
export const REQUESTED = 'Request sent. It takes effect after another administrator approves it under Approvals.';
const announce = () => { try { window.dispatchEvent(new Event('bri:approvals-changed')); } catch { /* no window */ } };

function NoticeLine({ notice }: { notice: Notice }) {
  return notice ? <p className={`ws-notice ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p> : null;
}

// Sends one request (or emergency action) with the authenticator step-up, and turns the answer into a notice.
function useRequest(after: () => Promise<void>) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const send = useCallback(async (go: () => Promise<Sent>, success = REQUESTED, conflict?: string) => {
    setBusy(true); setNotice(null);
    try {
      const result = await withStepUp(ensureFresh, go);
      if (!result) return false;
      if (!result.ok) { setNotice({ tone: 'error', text: result.status === 409 && conflict && !result.detail ? conflict : result.detail || plainError(result.status) }); return false; }
      setNotice({ tone: 'success', text: success }); announce(); await after(); return true;
    } finally { setBusy(false); }
  }, [ensureFresh, after]);
  return { send, busy, notice, setNotice, prompt };
}

export function OrganisationAdministration({ structureEnabled, initialTab = 'users' }: { structureEnabled: boolean; initialTab?: string }) {
  const [tab, setTab] = useState(TABS.some(([id]) => id === initialTab) ? initialTab : 'users');
  const [people, setPeople] = useState<People | null>(null);
  const [units, setUnits] = useState<Unit[]>([]);
  const [awaiting, setAwaiting] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    const [p, s, a] = await Promise.all([call<People>('customer-admin/people'),
      structureEnabled ? call<{ nodes: Unit[] }>('customer-admin/structure') : Promise.resolve(null),
      call<{ awaiting: number }>('customer-admin/approvals/summary')]);
    if (!p.ok) { setLoadError(p.detail); return; }
    setLoadError(null); setPeople(p.data);
    if (s?.ok && s.data) setUnits(s.data.nodes);
    if (a.ok && a.data) setAwaiting(a.data.awaiting);
  }, [structureEnabled]);
  useEffect(() => { void reload(); }, [reload]);
  const tabs = TABS.filter(([id]) => id !== 'structure' || structureEnabled);

  return <div className="ws-page">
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
  const { send, busy, notice, setNotice, prompt } = useRequest(onDone);
  const [form, setForm] = useState({ first_name: '', last_name: '', email: '', method: 'invitation' });
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!form.first_name.trim() || !form.last_name.trim() || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) {
      setNotice({ tone: 'error', text: 'Enter a first name, a last name and a valid email address.' }); return;
    }
    const done = await send(() => call('customer-admin/members', { method: 'POST', body: { ...form, email: form.email.trim() } }),
      `Request sent to add ${form.first_name.trim()} ${form.last_name.trim()}. The account is created when another administrator approves it under Approvals.`);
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
  </section>;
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
  const { send, busy, notice, prompt } = useRequest(onChange);
  const tree = useMemo(() => unitTree(units), [units]);
  const [role, setRole] = useState(data.roles[0]?.role_id ?? '');
  const [unit, setUnit] = useState(tree[0]?.node_id ?? '');
  const [confirmSuspend, setConfirmSuspend] = useState(false);
  const id = person.principal_id;
  const admin = person.kind === 'administrator';
  const assign = (role_id: string, scope_node_id: string, value: boolean) =>
    send(() => call('customer-admin/assignments', { method: 'POST', body: { principal_id: id, role_id, scope_node_id, assign: value } }));
  const suspend = () => send(() => call(admin ? `customer-admin/administrators/${id}/suspension` : `customer-admin/members/${id}/suspension`, { method: 'POST' }),
    `${personName(person)} is suspended now and signed out everywhere. Restoring needs the approval of a second administrator.`)
    .then(() => setConfirmSuspend(false));
  return <div className="ws-manage">
    <h3>Roles</h3>
    {person.is_self && <p className="ws-muted">You can request changes to your own roles. Another administrator approves them.</p>}
    {assigned.length > 0 && <ul className="ws-list">{assigned.map(a => <li key={a.role_id + a.scope_node_id}>
      {data.roles.find(r => r.role_id === a.role_id)?.name ?? 'Role'} in {units.find(u => u.node_id === a.scope_node_id)?.name ?? 'Organisation'}
      <button className="ws-link" type="button" disabled={busy} onClick={() => void assign(a.role_id, a.scope_node_id, false)}>Request removal</button></li>)}</ul>}
    {data.roles.length === 0 ? <p className="ws-muted">Create a role first under Roles.</p> : <div className="ws-form ws-inline">
      <label>Role<select value={role} onChange={e => setRole(e.target.value)}>{data.roles.map(r => <option key={r.role_id} value={r.role_id}>{r.name}</option>)}</select></label>
      <label>In unit<select value={unit} onChange={e => setUnit(e.target.value)}>{tree.map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>
      <button className="ws-button small" type="button" disabled={busy || !role || !unit} onClick={() => void assign(role, unit, true)}>Request role</button>
    </div>}
    <p className="ws-muted">A role in a unit also covers its sub-units.</p>
    <h3>Account</h3>
    <div className="ws-actions">
      {!admin && person.stage === 'invited' && person.status === 'active' && <>
        <button className="ws-button secondary small" type="button" disabled={busy}
          onClick={() => void send(() => call(`customer-admin/members/${id}/credentials`, { method: 'POST', body: { method: 'invitation' } }))}>Request new onboarding email</button>
        <button className="ws-button secondary small" type="button" disabled={busy}
          onClick={() => void send(() => call(`customer-admin/members/${id}/credentials`, { method: 'POST', body: { method: 'temporary_password' } }))}>Request new temporary password</button></>}
      {!admin && person.status === 'active' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => call(`customer-admin/people/${id}/administrator`, { method: 'POST', body: { appoint: true } }))}>Request administrator appointment</button>}
      {admin && person.status !== 'suspended' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => call(`customer-admin/people/${id}/administrator`, { method: 'POST', body: { appoint: false } }))}>
        {person.is_self ? 'Request removal of my administrator authority' : 'Request removal of administrator authority'}</button>}
      {person.status === 'suspended' && <button className="ws-button secondary small" type="button" disabled={busy}
        onClick={() => void send(() => call(`customer-admin/people/${id}/restore`, { method: 'POST', body: { administrator: admin } }))}>Request restoration</button>}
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
  const { send, busy, notice, setNotice, prompt } = useRequest(onChange);
  const [name, setName] = useState(role?.name ?? '');
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? ['knowledge:read']);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setNotice({ tone: 'error', text: 'Enter a name for the role.' }); return; }
    await send(() => call(role ? `customer-admin/roles/${role.role_id}` : 'customer-admin/roles',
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
          onClick={() => void send(() => call(`customer-admin/roles/${role.role_id}`, { method: 'DELETE' }))}>Request deletion</button>}
      </div>
    </form>
    {prompt}
    <NoticeLine notice={notice} />
  </section>;
}

// ---------------------------------------------------------------- structure
function StructurePanel({ units, onChange }: { units: Unit[]; onChange: () => Promise<void> }) {
  const tree = useMemo(() => unitTree(units), [units]);
  const [editing, setEditing] = useState<{ node?: Unit; parent?: string } | null>(null);
  const { send, busy, notice, setNotice, prompt } = useRequest(onChange);
  return <section className="ws-panel" aria-labelledby="structure-title">
    <div className="ws-panel-head"><h2 id="structure-title">Organisation structure</h2></div>
    <p className="ws-muted">Departments and teams decide where knowledge belongs and where roles apply. Changes take effect after approval by a second administrator.</p>
    <ul className="ws-tree">{tree.map(node => <li key={node.node_id} style={{ paddingLeft: `${node.depth * 22}px` }} data-unit={node.name}>
      <span className={`ws-unit-type type-${node.node_type}`}>{node.parent_node_id ? (node.node_type === 'team' ? 'Team' : node.node_type === 'department' ? 'Department' : 'Unit') : 'Organisation'}</span>
      <strong>{node.name}</strong>
      <span className="ws-tree-actions">
        <button className="ws-link" type="button" onClick={() => setEditing({ parent: node.node_id })}>Add unit</button>
        <button className="ws-link" type="button" onClick={() => setEditing({ node })}>{node.parent_node_id ? 'Edit' : 'Rename'}</button>
        {node.parent_node_id && <button className="ws-link danger" type="button" disabled={busy}
          onClick={() => void send(() => call(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'DELETE' }))}>Remove</button>}
      </span></li>)}</ul>
    {prompt}
    <NoticeLine notice={notice} />
    {editing && <UnitEditor tree={tree} node={editing.node} parent={editing.parent} onClose={() => setEditing(null)} onChange={onChange}
      onRequested={() => { setEditing(null); setNotice({ tone: 'success', text: REQUESTED }); }} />}
  </section>;
}

function UnitEditor({ tree, node, parent, onClose, onChange, onRequested }: { tree: (Unit & { depth: number })[]; node?: Unit; parent?: string; onClose: () => void; onChange: () => Promise<void>; onRequested: () => void }) {
  const root = !!node && !node.parent_node_id;
  const { send, busy, notice, setNotice, prompt } = useRequest(onChange);
  const [name, setName] = useState(node?.name ?? '');
  const [type, setType] = useState(node?.node_type && node.node_type !== 'root' && !root ? node.node_type : 'department');
  const [parentId, setParentId] = useState(node?.parent_node_id ?? parent ?? tree[0]?.node_id ?? '');
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setNotice({ tone: 'error', text: 'Enter a name.' }); return; }
    const body = { name: name.trim(), node_type: root ? 'unit' : type, parent_node_id: root ? node!.node_id : parentId };
    if (await send(() => node ? call(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'PUT', body })
      : call('customer-admin/structure', { method: 'POST', body }))) onRequested();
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
  pending: ['Waiting for approval', 'pending'], approved: ['Approved, being applied', 'pending'], completed: ['Approved and applied', 'positive'],
  rejected: ['Rejected', 'warning'], failed: ['Not applied', 'warning'], withdrawn: ['Withdrawn', 'neutral'], expired: ['Expired', 'neutral'],
};

function ApprovalsPanel({ onChange }: { onChange: () => Promise<void> }) {
  const [data, setData] = useState<Approvals | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    const r = await call<Approvals>('customer-admin/approvals');
    if (r.ok && r.data) { setData(r.data); setError(null); } else setError(r.detail);
  }, []);
  useEffect(() => { void load(); }, [load]);
  const refresh = useCallback(async () => { await Promise.all([load(), onChange()]); }, [load, onChange]);
  if (error) return <p className="ws-notice error" role="alert">{error}</p>;
  if (!data) return <p className="ws-muted" role="status">Loading…</p>;
  const open = data.requests.filter(r => r.status === 'pending');
  const mine = open.filter(r => r.requested_by_me);
  const toDecide = open.filter(r => r.can_decide);
  const others = open.filter(r => !r.requested_by_me && !r.can_decide);
  const done = data.requests.filter(r => r.status !== 'pending');
  return <>
    <section className="ws-panel" aria-labelledby="approvals-title">
      <h2 id="approvals-title">Approvals</h2>
      <p className="ws-muted">Administrative changes need two administrator accounts: one requests, another approves. Nothing changes until a request is approved; BRI checks everything again at that moment. Suspending someone in an emergency takes effect immediately.</p>
      {!data.can_approve && <p className="ws-notice warning" role="note">You cannot approve requests yet: only confirmed, eligible administrator accounts can approve.</p>}
    </section>
    <RequestList title="Waiting for your decision" empty="Nothing is waiting for your decision." items={toDecide} onChange={refresh} />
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

function RequestCard({ item, onChange }: { item: ChangeRequest; onChange: () => Promise<void> }) {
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
      if (result.status === 'completed' && result.setup === 'onboarding_email') {
        const mailed = await fetch(`/api/customer-admin/approvals/${item.request_id}/onboarding`, { method: 'POST', credentials: 'same-origin' }).catch(() => null);
        text += mailed?.ok ? ' The onboarding emails have been sent.' : ' The onboarding emails could not be sent; request new sign-in details for this user.';
      }
      setNotice({ tone: result.status === 'failed' ? 'error' : 'success', text });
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
      <div><strong>{item.title}</strong>{item.self_change && <span className="ws-tag">Own account</span>}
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
    {prompt}
    <NoticeLine notice={notice} />
    {secret && <TemporaryPassword secret={secret} onClose={() => { setSecret(null); void onChange(); }} />}
  </li>;
}

// ---------------------------------------------------------------- history
function HistoryPanel({ people }: { people: Person[] }) {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { void call<{ events: AuditEvent[] }>('customer-admin/audit').then(r => r.ok && r.data ? setEvents(r.data.events) : setError(r.detail)); }, []);
  const who = (id: string | null) => (id ? personName(people.find(p => p.principal_id === id)) : '—');
  return <section className="ws-panel" aria-labelledby="history-title">
    <h2 id="history-title">Administrative history</h2>
    <p className="ws-muted">Requests, approvals and changes to users, administrators, roles, structure and modules of your organisation. Knowledge has its own history on each record.</p>
    {error && <p className="ws-notice error" role="alert">{error}</p>}
    {!events && !error && <p className="ws-muted">Loading…</p>}
    {events && (events.length === 0 ? <p className="ws-empty">No administrative changes yet.</p>
      : <div className="ws-table-wrap"><table className="ws-table audit-table"><thead><tr><th>When</th><th>What</th><th>By</th><th>About</th></tr></thead>
        <tbody>{events.map(e => <tr key={e.event_id}><td>{formatWhen(e.at)}</td><td>{e.label}</td>
          <td>{e.label.includes('Black Raven Studios') ? 'Black Raven Studios' : who(e.actor_principal_id)}</td><td>{e.subject_principal_id ? who(e.subject_principal_id) : '—'}</td></tr>)}</tbody></table></div>)}
  </section>;
}
