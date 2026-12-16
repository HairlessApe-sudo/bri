'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAuthenticatorStepUp, withStepUp } from '@/components/authenticator-step-up';
import { PERMISSION_LABELS, call, formatWhen, plainError, unitTree, type Unit } from '@/lib/workspace-client';

type Person = { principal_id: string; kind: 'administrator' | 'member'; status: string; stage: string; email: string | null;
  first_name: string; last_name: string; invited_at: string | null; last_sign_in_at: string | null; is_self: boolean };
type Role = { role_id: string; name: string; permissions: string[]; holders: number };
type Assignment = { principal_id: string; role_id: string; scope_node_id: string };
type People = { people: Person[]; roles: Role[]; assignments: Assignment[] };
type Event = { event_id: string; at: string; label: string; outcome: string; actor_principal_id: string | null; subject_principal_id: string | null };
type Notice = { tone: 'success' | 'error'; text: string } | null;

const TABS = [['users', 'Users'], ['roles', 'Roles'], ['structure', 'Organisation structure'], ['history', 'History']] as const;
const personName = (p?: Person) => (p ? ([p.first_name, p.last_name].filter(Boolean).join(' ') || p.email || 'User') : 'Someone');

function NoticeLine({ notice }: { notice: Notice }) {
  return notice ? <p className={`ws-notice ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p> : null;
}

export function OrganisationAdministration({ structureEnabled, initialTab = 'users' }: { structureEnabled: boolean; initialTab?: string }) {
  const [tab, setTab] = useState(TABS.some(([id]) => id === initialTab) ? initialTab : 'users');
  const [people, setPeople] = useState<People | null>(null);
  const [units, setUnits] = useState<Unit[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    const [p, s] = await Promise.all([call<People>('customer-admin/people'), structureEnabled ? call<{ nodes: Unit[] }>('customer-admin/structure') : Promise.resolve(null)]);
    if (!p.ok) { setLoadError(p.detail); return; }
    setLoadError(null); setPeople(p.data);
    if (s?.ok && s.data) setUnits(s.data.nodes);
  }, [structureEnabled]);
  useEffect(() => { void reload(); }, [reload]);
  const tabs = TABS.filter(([id]) => id !== 'structure' || structureEnabled);

  return <div className="ws-page">
    <div className="ws-tabs" role="tablist" aria-label="Administration">
      {tabs.map(([id, label]) => <button key={id} role="tab" type="button" id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
        className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}</button>)}
    </div>
    {loadError && <p className="ws-notice error" role="alert">{loadError}</p>}
    {!people && !loadError && <p className="ws-muted" role="status">Loading…</p>}
    {people && <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
      {tab === 'users' && <UsersPanel data={people} units={units} onChange={reload} />}
      {tab === 'roles' && <RolesPanel data={people} onChange={reload} />}
      {tab === 'structure' && <StructurePanel units={units} onChange={reload} />}
      {tab === 'history' && <HistoryPanel people={people.people} roles={people.roles} />}
    </div>}
  </div>;
}

// ---------------------------------------------------------------- users
function UsersPanel({ data, units, onChange }: { data: People; units: Unit[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useState<string | null>(null);
  const roleName = (id: string) => data.roles.find(r => r.role_id === id)?.name ?? 'Role';
  const unitName = (id: string) => units.find(u => u.node_id === id)?.name ?? 'Organisation';
  return <>
    <AddUserForm onDone={onChange} />
    <section className="ws-panel" aria-labelledby="users-title">
      <div className="ws-panel-head"><h2 id="users-title">People</h2><span className="ws-count">{data.people.length}</span></div>
      <div className="ws-table-wrap"><table className="ws-table">
        <thead><tr><th>Name</th><th>Type</th><th>Status</th><th>Roles</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data.people.map(person => {
          const assigned = data.assignments.filter(a => a.principal_id === person.principal_id);
          return [<tr key={person.principal_id} data-person={person.email ?? ''}>
            <td><strong>{personName(person)}</strong>{person.is_self && <span className="ws-tag">You</span>}<small className="ws-sub">{person.email}</small></td>
            <td>{person.kind === 'administrator' ? 'Administrator' : 'User'}</td>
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
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [form, setForm] = useState({ first_name: '', last_name: '', email: '', method: 'invitation' });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!form.first_name.trim() || !form.last_name.trim() || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) {
      setNotice({ tone: 'error', text: 'Enter a first name, a last name and a valid email address.' }); return;
    }
    setBusy(true); setNotice(null); setSecret(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<{ principal_id: string; setup: string; temporary_password?: string }>('customer-admin/members', { method: 'POST', body: { ...form, email: form.email.trim() } }));
      if (!sent) return;
      if (!sent.ok || !sent.data) { setNotice({ tone: 'error', text: sent.status === 409 ? 'This email address already belongs to a BRI account.' : sent.detail }); return; }
      if (sent.data.temporary_password) setSecret({ email: form.email.trim(), password: sent.data.temporary_password });
      let text = `${form.first_name} ${form.last_name} has been added.`;
      if (form.method === 'invitation' && sent.data.setup === 'onboarding_email') {
        const mailed = await fetch(`/api/customer-admin/members/${sent.data.principal_id}/onboarding`, { method: 'POST', credentials: 'same-origin' }).catch(() => null);
        text += mailed?.ok ? ' The onboarding emails have been sent.' : ' The onboarding emails could not be sent yet; use Resend onboarding email.';
      }
      setNotice({ tone: 'success', text }); setForm({ first_name: '', last_name: '', email: '', method: 'invitation' });
      await onDone();
    } finally { setBusy(false); }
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
      <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy}>{busy ? 'Adding…' : 'Add user'}</button></div>
    </form>
    {prompt}
    <NoticeLine notice={notice} />
    {secret && <TemporaryPassword secret={secret} onClose={() => setSecret(null)} />}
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
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const tree = useMemo(() => unitTree(units), [units]);
  const [role, setRole] = useState(data.roles[0]?.role_id ?? '');
  const [unit, setUnit] = useState(tree[0]?.node_id ?? '');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  async function act(label: string, send: () => Promise<{ status: number; ok: boolean; detail: string }>, success: string) {
    setBusy(true); setNotice(null);
    try {
      const result = await withStepUp(ensureFresh, send);
      if (!result) return;
      setNotice(result.ok ? { tone: 'success', text: success } : { tone: 'error', text: result.detail || `${label} failed.` });
      if (result.ok) await onChange();
    } finally { setBusy(false); }
  }
  const assign = (role_id: string, scope_node_id: string, value: boolean) => act(value ? 'Assigning' : 'Removing',
    () => call('customer-admin/assignments', { method: 'POST', body: { principal_id: person.principal_id, role_id, scope_node_id, assign: value } }),
    value ? 'Role assigned. It applies at the user’s next request.' : 'Role removed.');
  async function resend() {
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, async () => {
        const r = await fetch(`/api/customer-admin/members/${person.principal_id}/onboarding`, { method: 'POST', credentials: 'same-origin' });
        let body: { detail?: string } | null = null; try { body = await r.json(); } catch { body = null; }
        return { status: r.status, ok: r.ok, detail: body?.detail ?? plainError(r.status) };
      });
      if (sent) setNotice(sent.ok ? { tone: 'success', text: 'The onboarding emails have been sent. Earlier setup links no longer work.' } : { tone: 'error', text: sent.detail });
    } finally { setBusy(false); }
  }
  async function newPassword() {
    setBusy(true); setNotice(null); setSecret(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call<{ temporary_password: string; email: string }>(`customer-admin/members/${person.principal_id}/temporary-password`, { method: 'POST' }));
      if (!sent) return;
      if (sent.ok && sent.data) setSecret({ email: sent.data.email, password: sent.data.temporary_password });
      else setNotice({ tone: 'error', text: sent.status === 409 ? 'This user has already chosen their own password.' : sent.detail });
    } finally { setBusy(false); }
  }
  const member = person.kind === 'member';
  return <div className="ws-manage">
    {person.is_self ? <p className="ws-muted">Your own roles are assigned by another administrator of your organisation.</p> : <>
      <h3>Roles</h3>
      {assigned.length > 0 && <ul className="ws-list">{assigned.map(a => <li key={a.role_id + a.scope_node_id}>
        {data.roles.find(r => r.role_id === a.role_id)?.name ?? 'Role'} in {units.find(u => u.node_id === a.scope_node_id)?.name ?? 'Organisation'}
        <button className="ws-link" type="button" disabled={busy} onClick={() => void assign(a.role_id, a.scope_node_id, false)}>Remove</button></li>)}</ul>}
      {data.roles.length === 0 ? <p className="ws-muted">Create a role first under Roles.</p> : <div className="ws-form ws-inline">
        <label>Role<select value={role} onChange={e => setRole(e.target.value)}>{data.roles.map(r => <option key={r.role_id} value={r.role_id}>{r.name}</option>)}</select></label>
        <label>In unit<select value={unit} onChange={e => setUnit(e.target.value)}>{tree.map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>
        <button className="ws-button small" type="button" disabled={busy || !role || !unit} onClick={() => void assign(role, unit, true)}>Assign role</button>
      </div>}
      <p className="ws-muted">A role in a unit also covers its sub-units.</p>
    </>}
    {member && !person.is_self && <>
      <h3>Account</h3>
      <div className="ws-actions">
        {person.stage === 'invited' && <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => void resend()}>Resend onboarding email</button>}
        {person.stage === 'invited' && <button className="ws-button secondary small" type="button" disabled={busy} onClick={() => void newPassword()}>New temporary password</button>}
        {person.status === 'active' && <button className="ws-button danger small" type="button" disabled={busy}
          onClick={() => void act('Suspending', () => call(`customer-admin/members/${person.principal_id}/status`, { method: 'POST', body: { suspended: true } }), 'User suspended. Their sessions have ended.')}>Suspend user</button>}
        {person.status === 'suspended' && <button className="ws-button secondary small" type="button" disabled={busy}
          onClick={() => void act('Restoring', () => call(`customer-admin/members/${person.principal_id}/status`, { method: 'POST', body: { suspended: false } }), 'User restored.')}>Restore user</button>}
      </div>
    </>}
    {!member && !person.is_self && <p className="ws-muted">Administrator accounts are managed with Black Raven Studios.</p>}
    {prompt}
    <NoticeLine notice={notice} />
    {secret && <TemporaryPassword secret={secret} onClose={() => setSecret(null)} />}
  </div>;
}

// ---------------------------------------------------------------- roles
function RolesPanel({ data, onChange }: { data: People; onChange: () => Promise<void> }) {
  const [editing, setEditing] = useState<Role | 'new' | null>(data.roles.length ? null : 'new');
  return <>
    <section className="ws-panel" aria-labelledby="roles-title">
      <div className="ws-panel-head"><h2 id="roles-title">Roles</h2>
        <button className="ws-button small" type="button" onClick={() => setEditing('new')}>New role</button></div>
      <p className="ws-muted">A role is a set of permissions. Give it to users in a unit under Users. Administrators manage the organisation; they only see knowledge through roles like everyone else.</p>
      {data.roles.length === 0 ? <p className="ws-empty">No roles yet. Create the first role, for example “Knowledge reader” or “Knowledge editor”.</p>
        : <div className="ws-table-wrap"><table className="ws-table"><thead><tr><th>Role</th><th>Permissions</th><th>Holders</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{data.roles.map(role => <tr key={role.role_id}><td><strong>{role.name}</strong></td>
            <td>{role.permissions.map(p => <span key={p} className="ws-chip">{PERMISSION_LABELS[p]?.label ?? p}</span>)}</td>
            <td>{role.holders}</td><td><button className="ws-button secondary small" type="button" onClick={() => setEditing(role)}>Edit</button></td></tr>)}</tbody></table></div>}
    </section>
    {editing && <RoleEditor role={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onChange={onChange} />}
  </>;
}

function RoleEditor({ role, onClose, onChange }: { role: Role | null; onClose: () => void; onChange: () => Promise<void> }) {
  const { ensureFresh, prompt } = useAuthenticatorStepUp();
  const [name, setName] = useState(role?.name ?? '');
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? ['knowledge:read']);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setNotice({ tone: 'error', text: 'Enter a name for the role.' }); return; }
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call(role ? `customer-admin/roles/${role.role_id}` : 'customer-admin/roles',
        { method: role ? 'PUT' : 'POST', body: { name: name.trim(), permissions } }));
      if (!sent) return;
      if (!sent.ok) { setNotice({ tone: 'error', text: sent.detail }); return; }
      await onChange(); onClose();
    } finally { setBusy(false); }
  }
  async function remove() {
    if (!role) return;
    setBusy(true); setNotice(null);
    try {
      const sent = await withStepUp(ensureFresh, () => call(`customer-admin/roles/${role.role_id}`, { method: 'DELETE' }));
      if (!sent) return;
      if (!sent.ok) { setNotice({ tone: 'error', text: sent.status === 409 ? 'Remove this role from all users before deleting it.' : sent.detail }); return; }
      await onChange(); onClose();
    } finally { setBusy(false); }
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
        <button className="ws-button" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save role'}</button>
        <button className="ws-button secondary" type="button" onClick={onClose} disabled={busy}>Cancel</button>
        {role && <button className="ws-button danger" type="button" onClick={() => void remove()} disabled={busy}>Delete role</button>}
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
  const [notice, setNotice] = useState<Notice>(null);
  async function remove(node: Unit) {
    setNotice(null);
    const result = await call(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'DELETE' });
    if (!result.ok) { setNotice({ tone: 'error', text: result.status === 409 ? `${node.name} still has sub-units, roles or knowledge. Move or remove those first.` : result.detail }); return; }
    setNotice({ tone: 'success', text: `${node.name} removed.` }); await onChange();
  }
  return <section className="ws-panel" aria-labelledby="structure-title">
    <div className="ws-panel-head"><h2 id="structure-title">Organisation structure</h2></div>
    <p className="ws-muted">Departments and teams decide where knowledge belongs and where roles apply.</p>
    <ul className="ws-tree">{tree.map(node => <li key={node.node_id} style={{ paddingLeft: `${node.depth * 22}px` }} data-unit={node.name}>
      <span className={`ws-unit-type type-${node.node_type}`}>{node.parent_node_id ? (node.node_type === 'team' ? 'Team' : node.node_type === 'department' ? 'Department' : 'Unit') : 'Organisation'}</span>
      <strong>{node.name}</strong>
      <span className="ws-tree-actions">
        <button className="ws-link" type="button" onClick={() => setEditing({ parent: node.node_id })}>Add unit</button>
        <button className="ws-link" type="button" onClick={() => setEditing({ node })}>{node.parent_node_id ? 'Edit' : 'Rename'}</button>
        {node.parent_node_id && <button className="ws-link danger" type="button" onClick={() => void remove(node)}>Remove</button>}
      </span></li>)}</ul>
    <NoticeLine notice={notice} />
    {editing && <UnitEditor tree={tree} node={editing.node} parent={editing.parent} onClose={() => setEditing(null)}
      onSaved={async text => { setNotice({ tone: 'success', text }); setEditing(null); await onChange(); }} />}
  </section>;
}

function UnitEditor({ tree, node, parent, onClose, onSaved }: { tree: (Unit & { depth: number })[]; node?: Unit; parent?: string; onClose: () => void; onSaved: (text: string) => Promise<void> }) {
  const root = !!node && !node.parent_node_id;
  const [name, setName] = useState(node?.name ?? '');
  const [type, setType] = useState(node?.node_type && node.node_type !== 'root' ? node.node_type : 'department');
  const [parentId, setParentId] = useState(node?.parent_node_id ?? parent ?? tree[0]?.node_id ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) { setError('Enter a name.'); return; }
    setBusy(true); setError(null);
    const body = { name: name.trim(), node_type: root ? 'unit' : type, parent_node_id: root ? node!.node_id : parentId };
    const result = node ? await call(`customer-admin/structure/${encodeURIComponent(node.node_id)}`, { method: 'PUT', body })
      : await call('customer-admin/structure', { method: 'POST', body });
    setBusy(false);
    if (!result.ok) { setError(result.detail); return; }
    await onSaved(node ? `${name.trim()} saved.` : `${name.trim()} added.`);
  }
  return <form className="ws-form ws-subform" onSubmit={save} noValidate aria-label={node ? 'Edit unit' : 'Add unit'}>
    <h3>{node ? `Edit ${node.name}` : 'Add a unit'}</h3>
    <label>Name<input value={name} maxLength={120} onChange={e => setName(e.target.value)} autoFocus /></label>
    {!root && <label>Type<select value={type} onChange={e => setType(e.target.value)}><option value="department">Department</option><option value="team">Team</option><option value="unit">Other unit</option></select></label>}
    {!root && <label>Part of<select value={parentId} onChange={e => setParentId(e.target.value)}>
      {tree.filter(u => u.node_id !== node?.node_id).map(u => <option key={u.node_id} value={u.node_id}>{' '.repeat(u.depth)}{u.name}</option>)}</select></label>}
    {error && <p className="ws-notice error" role="alert">{error}</p>}
    <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
      <button className="ws-button secondary" type="button" onClick={onClose}>Cancel</button></div>
  </form>;
}

// ---------------------------------------------------------------- history
function HistoryPanel({ people, roles }: { people: Person[]; roles: Role[] }) {
  const [events, setEvents] = useState<Event[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { void call<{ events: Event[] }>('customer-admin/audit').then(r => r.ok && r.data ? setEvents(r.data.events) : setError(r.detail)); }, []);
  const who = (id: string | null) => (id ? personName(people.find(p => p.principal_id === id)) : '—');
  void roles;
  return <section className="ws-panel" aria-labelledby="history-title">
    <h2 id="history-title">Administrative history</h2>
    <p className="ws-muted">Changes to users, roles, modules and administrators of your organisation. Knowledge has its own history on each record.</p>
    {error && <p className="ws-notice error" role="alert">{error}</p>}
    {!events && !error && <p className="ws-muted">Loading…</p>}
    {events && (events.length === 0 ? <p className="ws-empty">No administrative changes yet.</p>
      : <div className="ws-table-wrap"><table className="ws-table"><thead><tr><th>When</th><th>What</th><th>By</th><th>About</th></tr></thead>
        <tbody>{events.map(e => <tr key={e.event_id}><td>{formatWhen(e.at)}</td><td>{e.label}</td>
          <td>{e.label.includes('Black Raven Studios') ? 'Black Raven Studios' : who(e.actor_principal_id)}</td><td>{e.subject_principal_id ? who(e.subject_principal_id) : '—'}</td></tr>)}</tbody></table></div>)}
  </section>;
}
