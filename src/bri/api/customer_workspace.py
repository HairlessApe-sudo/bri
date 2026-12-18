"""Release 4: customer modules, customer administration, organisation structure and the knowledge library.

Security model (db/iam_changes/0013_customer_workspace_foundation.sql):
* Module settings are platform-controlled (BRS) and enforced here on every module request; a setting never grants
  access to anyone, it only switches a module on for the customer's own users.
* Customer administration (roles, members, onboarding) runs through SECURITY DEFINER functions on the dedicated
  customer-administration login; the database authorises the administrator (active, confirmed, activated customer,
  TOTP within 15 minutes for changes).
* Organisation structure and the knowledge library are written through the guarded, tenant-isolated API role.
  Structure changes require administrator status; library actions require the caller's own scoped permissions
  (a permission at a unit covers its sub-units). Administrative status never grants knowledge access, and platform
  administrators never act inside a customer's library.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import unicodedata
import zipfile
from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
from defusedxml import ElementTree
from pydantic import BaseModel, ConfigDict, Field, field_validator

from bri.access.policy import Principal
from bri.api.authentication import AuthenticatedIdentity
from bri.api.customer_administration import (
    CustomerConflict,
    CustomerPreparationDenied,
    _dedicated,
    _totp,
)
from bri.api.database import DatabaseUnavailable, TenantSession

MODULES = ('knowledge', 'ai')
CATEGORIES = ('policy', 'procedure', 'guidance', 'decision', 'lesson', 'reference', 'other')
ROLE_PERMISSIONS = ('organisation:read', 'knowledge:read', 'knowledge:propose', 'knowledge:review', 'knowledge:publish',
                    'ai_question:ask')
CUSTOMER_ADMIN_MFA_SECONDS = 15 * 60
# The database decides the window: 15 minutes normally, 60 minutes for permitted changes in Organisation Setup Mode.
SETUP_MODE_MFA_SECONDS = 60 * 60
PLATFORM_MFA_SECONDS = 60 * 60
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_BODY_CHARS = 200_000
TENANT = re.compile(r'tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]')
NODE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')


def flag(name: str) -> bool:
    return os.environ.get(name) == 'qualified'


def _plain(value: str, limit: int) -> str:
    value = ' '.join(value.split())
    if not value or len(value) > limit or any(unicodedata.category(ch) in {'Cc', 'Cf', 'Zl', 'Zp'} for ch in value):
        raise ValueError('invalid text')
    return value


class Denied(Exception):
    """The caller may not perform this operation."""


class NotFound(Exception):
    pass


class Invalid(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- platform: modules
class ModuleChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool


def _session(identity: AuthenticatedIdentity) -> tuple:
    return UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer


def read_customer_modules(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str) -> list[dict]:
    uid, sid, issuer = _session(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            rows = conn.execute('SELECT * FROM bri.read_customer_modules(%s,%s,%s,%s)', (uid, sid, issuer, customer)).fetchall()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer modules unavailable') from exc
    return [{'module': m, 'enabled': bool(e), 'changed_at': c.isoformat() if c else None} for m, e, c in rows]


def set_customer_module(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, module: str,
                        enabled: bool, request_id: UUID) -> dict:
    if module not in MODULES:
        raise NotFound
    uid, sid, issuer = _session(identity)
    totp = _totp(identity, PLATFORM_MFA_SECONDS)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT * FROM bri.set_customer_module(%s,%s,%s,%s,%s,%s,%s,%s)',
                               (customer, uid, sid, issuer, totp, module, enabled, request_id)).fetchone()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer module change unavailable') from exc
    return {'module': row[0], 'enabled': bool(row[1]), 'changed_at': row[2].isoformat() if row[2] else None}


def enabled_modules(session: TenantSession) -> list[str]:
    """The customer's enabled optional modules, read in its own guarded context. Before 0013 is installed: none."""
    connection = session.connection
    try:
        with connection.transaction():  # a savepoint: a missing table must not abort the caller's transaction
            rows = connection.execute('SELECT module FROM bri.customer_modules WHERE tenant_id=%s AND enabled',
                                      (session.tenant_id,)).fetchall()
    except psycopg.errors.UndefinedTable:
        return []
    return sorted(r[0] for r in rows if r[0] in MODULES)


# ---------------------------------------------------------------- customer administration
class RoleDefinition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    permissions: list[str] = Field(max_length=10)

    @field_validator('name')
    @classmethod
    def plain_name(cls, value: str) -> str:
        return _plain(value, 80)

    @field_validator('permissions')
    @classmethod
    def known(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value) or any(p not in ROLE_PERMISSIONS for p in value):
            raise ValueError('unknown permission')
        return sorted(value)


class RoleAssignment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    principal_id: UUID
    role_id: str = Field(pattern=r'^cr-[a-z0-9][a-z0-9-]{1,40}$')
    scope_node_id: str = Field(min_length=1, max_length=128)
    assign: bool


class MemberAccount(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    method: str = Field(pattern=r'^(invitation|temporary_password)$')

    @field_validator('first_name', 'last_name')
    @classmethod
    def plain(cls, value: str) -> str:
        return _plain(value, 80)

    @field_validator('email')
    @classmethod
    def lower(cls, value: str) -> str:
        return value.strip().lower()


class PersonKind(BaseModel):
    model_config = ConfigDict(extra='forbid')
    administrator: bool = False


class AdministratorChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    appoint: bool


class CredentialsChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    method: str = Field(pattern=r'^(invitation|temporary_password)$')


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_ids: list[UUID] = Field(min_length=1, max_length=100)


class BatchTitle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=120)

    @field_validator('title')
    @classmethod
    def plain(cls, value: str) -> str:
        return _plain(value, 120)


class Rejection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reason: str = Field(min_length=1, max_length=500)

    @field_validator('reason')
    @classmethod
    def plain(cls, value: str) -> str:
        return _plain(value, 500)


def role_id_for(name: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()).strip('-')
    return f'cr-{(slug or "role")[:30]}-{uuid4().hex[:6]}'


def _admin_call(supabase_url: str, dsn: str, sql: str, args: tuple, *, fetch: str = 'one'):
    try:
        with _dedicated(supabase_url, dsn) as conn:
            cursor = conn.execute(sql, args)
            return cursor.fetchall() if fetch == 'all' else cursor.fetchone() if fetch == 'one' else None
    except psycopg.errors.InsufficientPrivilege as exc:
        raise Denied from exc
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except (psycopg.errors.ObjectInUse, psycopg.errors.ObjectNotInPrerequisiteState) as exc:
        raise CustomerConflict from exc
    except psycopg.errors.NoDataFound as exc:
        raise NotFound from exc
    except psycopg.errors.InvalidParameterValue as exc:
        raise Invalid('The request is not valid.') from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer administration unavailable') from exc


def _writer_args(identity: AuthenticatedIdentity) -> tuple:
    try:
        totp = _totp(identity, SETUP_MODE_MFA_SECONDS)
    except CustomerPreparationDenied as exc:
        raise Denied from exc
    return (*_session(identity), totp)


def _iso(value):
    return value.isoformat() if value else None


def read_people(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str) -> dict:
    uid, sid, issuer = _session(identity)
    people = _admin_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_people(%s,%s,%s,%s)', (customer, uid, sid, issuer), fetch='all')
    roles = _admin_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_roles(%s,%s,%s,%s)', (customer, uid, sid, issuer), fetch='all')
    assignments = _admin_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_assignments(%s,%s,%s,%s)', (customer, uid, sid, issuer), fetch='all')
    def stage(mtype, status, confirmed, last_sign_in, change_required):
        if status == 'suspended':
            return 'suspended'
        if change_required or not last_sign_in:
            return 'invited'
        return 'active'
    return {
        'people': [{'principal_id': str(p), 'kind': 'administrator' if t == 'admin' else 'member', 'status': s,
                    'stage': stage(t, s, c, l, r), 'email': mail, 'first_name': f or '', 'last_name': n or '',
                    'invited_at': _iso(i), 'last_sign_in_at': _iso(l), 'is_self': bool(me), 'eligible': bool(e)}
                   for p, t, s, mail, f, n, i, c, l, r, me, e in people],
        'roles': [{'role_id': r, 'name': n, 'permissions': list(ps or []), 'holders': h} for r, n, ps, h in roles],
        'assignments': [{'principal_id': str(p), 'role_id': r, 'scope_node_id': n, 'assigned_at': _iso(a)} for p, r, n, a in assignments],
    }


class Refused(Exception):
    """A request or decision the database refused, with its plain-language reason (shown to the administrator)."""
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


_REFUSALS = {'22023': 422, '55000': 409, '55006': 409, '23505': 409, 'P0002': 404}


def _change_call(supabase_url: str, dsn: str, sql: str, args: tuple, *, fetch: str = 'one'):
    """Approval workflow calls: the database's own explanation is passed on for refusals it raises deliberately."""
    try:
        with _dedicated(supabase_url, dsn) as conn:
            cursor = conn.execute(sql, args)
            return cursor.fetchall() if fetch == 'all' else cursor.fetchone() if fetch == 'one' else None
    except psycopg.errors.InsufficientPrivilege as exc:
        message = exc.diag.message_primary or ''
        if message.startswith(('You cannot decide your own request', 'Only a confirmed, eligible administrator',
                               'Changes that need a second administrator')):
            raise Refused(403, message) from exc
        raise Denied from exc
    except psycopg.Error as exc:
        status = _REFUSALS.get(exc.sqlstate or '')
        if status is not None and exc.diag.message_primary:
            raise Refused(status, exc.diag.message_primary) from exc
        raise DatabaseUnavailable('customer administration unavailable') from exc


KINDS = ('role.save', 'role.delete', 'role.assign', 'role.unassign', 'member.add', 'member.credentials', 'member.restore',
         'admin.appoint', 'admin.remove', 'admin.restore', 'structure.create', 'structure.update', 'structure.delete')


def request_change(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, kind: str,
                   subject: UUID | None, target: str, proposed: dict, request_id: UUID, batch: UUID | None = None,
                   transport=None) -> dict:
    """Records an administrative change: a request for a second administrator, a draft in the given batch, or (in
    Organisation Setup Mode, for permitted changes) applied at once. The database decides which."""
    if kind not in KINDS:
        raise Invalid('Unknown administrative change.')
    args = _writer_args(identity)
    change, status = _change_call(supabase_url, dsn, 'SELECT * FROM bri.request_admin_change(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                                  (customer, *args, kind, subject, target, json.dumps(proposed), batch, request_id))
    reply = {'request_id': str(change), 'status': status, 'kind': kind}
    if status == 'approved':  # setup mode: an account change carried out at the provider right away
        reply.update(_complete_account_change(supabase_url, dsn, identity, customer, change, args, request_id, transport))
    if reply['status'] == 'completed':
        reply['setup_mode'] = True
    return reply


def request_role(supabase_url, dsn, identity, customer, role_id: str | None, payload: RoleDefinition, request_id,
                 batch: UUID | None = None) -> dict:
    role = role_id or role_id_for(payload.name)
    if not re.fullmatch(r'cr-[a-z0-9][a-z0-9-]{1,40}', role):
        raise NotFound
    return request_change(supabase_url, dsn, identity, customer, 'role.save', None, role,
                          {'name': payload.name, 'permissions': payload.permissions}, request_id, batch)


def request_node(supabase_url, dsn, identity, customer, node_id: str | None, payload: NodeChange, request_id,
                 root_type: str | None = None, batch: UUID | None = None) -> dict:
    """root_type: the organisation itself (only its name can change; its type and position stay)."""
    node = node_id or f'unit-{uuid4().hex[:12]}'
    proposed = {'name': payload.name, 'node_type': payload.node_type, 'parent_node_id': payload.parent_node_id}
    if root_type is not None:
        proposed = {'name': payload.name, 'node_type': root_type, 'parent_node_id': None}
    return request_change(supabase_url, dsn, identity, customer, 'structure.update' if node_id else 'structure.create',
                          None, node, proposed, request_id, batch)


def suspend_member(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, subject: UUID,
                   request_id: UUID) -> dict:
    """Emergency suspension of a user: immediate, no approval (restoring is a request)."""
    _change_call(supabase_url, dsn, 'SELECT bri.suspend_customer_member(%s,%s,%s,%s,%s,%s,%s)',
                 (customer, *_writer_args(identity), subject, request_id))
    return {'principal_id': str(subject), 'status': 'suspended'}


def create_batch(supabase_url, dsn, identity, customer, title: str, request_id) -> dict:
    row = _change_call(supabase_url, dsn, 'SELECT bri.create_admin_batch(%s,%s,%s,%s,%s,%s,%s)',
                       (customer, *_writer_args(identity), title, request_id))
    return {'batch_id': str(row[0]), 'title': title, 'status': 'draft'}


def submit_batch(supabase_url, dsn, identity, customer, batch: UUID, request_id) -> dict:
    row = _change_call(supabase_url, dsn, 'SELECT bri.submit_admin_batch(%s,%s,%s,%s,%s,%s,%s)',
                       (customer, *_writer_args(identity), batch, request_id))
    return {'batch_id': str(batch), 'status': 'submitted', 'changes': int(row[0])}


def withdraw_batch(supabase_url, dsn, identity, customer, batch: UUID, request_id) -> dict:
    _change_call(supabase_url, dsn, 'SELECT bri.withdraw_admin_batch(%s,%s,%s,%s,%s,%s,%s)',
                 (customer, *_writer_args(identity), batch, request_id))
    return {'batch_id': str(batch), 'status': 'withdrawn'}


def approve_selected(supabase_url, dsn, identity, customer, changes: list[UUID], request_id, transport=None) -> dict:
    """Approve several requests in one action. Dependent changes are applied together or not at all; account changes
    are then carried out at the provider one by one (each completes or fails on its own)."""
    args = _writer_args(identity)
    rows = _change_call(supabase_url, dsn, 'SELECT * FROM bri.decide_admin_changes(%s,%s,%s,%s,%s,%s,%s)',
                        (customer, *args, [str(c) for c in changes], request_id), fetch='all')
    results = []
    for change, status, outcome, kind, subject in rows:
        item = {'request_id': str(change), 'status': status, 'outcome': outcome, 'kind': kind}
        if status == 'approved':
            item.update(_complete_account_change(supabase_url, dsn, identity, customer, change, args, request_id, transport))
        results.append(item)
    return {'results': results}


def read_setup_mode(supabase_url, dsn, identity, customer) -> dict:
    """Platform view of Organisation Setup Mode for one customer (BRS Platform Administration)."""
    uid, sid, issuer = _session(identity)
    row = _change_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_setup_mode(%s,%s,%s,%s)', (uid, sid, issuer, customer))
    active, enabled, expires, ended, until, can_enable = row
    return {'active': bool(active), 'enabled_at': _iso(enabled), 'expires_at': _iso(expires), 'ended_at': _iso(ended),
            'available_until': _iso(until), 'can_enable': bool(can_enable)}


def set_setup_mode(supabase_url, dsn, identity, customer, turn_on: bool, request_id) -> dict:
    try:
        totp = _totp(identity, PLATFORM_MFA_SECONDS)
    except CustomerPreparationDenied as exc:
        raise Denied from exc
    uid, sid, issuer = _session(identity)
    _change_call(supabase_url, dsn, 'SELECT * FROM bri.set_customer_setup_mode(%s,%s,%s,%s,%s,%s,%s)',
                 (customer, uid, sid, issuer, totp, turn_on, request_id), fetch='all')
    return read_setup_mode(supabase_url, dsn, identity, customer)


class ServiceChange(BaseModel):
    """Suspend or reactivate a customer (BRS); a reason is always recorded."""
    model_config = ConfigDict(extra='forbid')
    suspended: bool
    reason: str = Field(min_length=3, max_length=500)

    @field_validator('reason')
    @classmethod
    def plain(cls, value: str) -> str:
        return _plain(value, 500)


def read_service_state(supabase_url, dsn, identity, customer) -> dict:
    """Platform view of a customer's service state (active or suspended) with its recent history."""
    uid, sid, issuer = _session(identity)
    status, reason, changed, via, history = _change_call(
        supabase_url, dsn, 'SELECT * FROM bri.read_customer_service_state(%s,%s,%s,%s)', (uid, sid, issuer, customer))
    return {'status': status, 'reason': reason, 'changed_at': _iso(changed), 'changed_via': via,
            'history': [{'status': h['status'], 'reason': h['reason'], 'at': h['at'], 'via': h['via']} for h in (history or [])]}


def read_service_states(supabase_url, dsn, identity) -> dict:
    uid, sid, issuer = _session(identity)
    rows = _change_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_service_states(%s,%s,%s)', (uid, sid, issuer), fetch='all')
    return {'customers': [{'tenant_id': t, 'status': s, 'changed_at': _iso(c)} for t, s, c in rows]}


def set_service_state(supabase_url, dsn, identity, customer, suspend: bool, reason: str, request_id) -> dict:
    """Suspend or reactivate a customer (platform administrator, 60-minute verification, recorded reason)."""
    try:
        totp = _totp(identity, PLATFORM_MFA_SECONDS)
    except CustomerPreparationDenied as exc:
        raise Denied from exc
    uid, sid, issuer = _session(identity)
    _, _, ended = _change_call(supabase_url, dsn, 'SELECT * FROM bri.set_customer_service_state(%s,%s,%s,%s,%s,%s,%s,%s)',
                               (customer, uid, sid, issuer, totp, suspend, reason, request_id))
    return {**read_service_state(supabase_url, dsn, identity, customer), 'sessions_ended': int(ended or 0)}


def read_customer_setup(supabase_url, dsn, identity, customer) -> dict:
    uid, sid, issuer = _session(identity)
    active, enabled, expires, ended = _change_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_setup(%s,%s,%s,%s)',
                                                   (customer, uid, sid, issuer))
    return {'active': bool(active), 'enabled_at': _iso(enabled), 'expires_at': _iso(expires), 'ended_at': _iso(ended)}


def end_customer_setup(supabase_url, dsn, identity, customer, request_id) -> dict:
    try:
        totp = _totp(identity, CUSTOMER_ADMIN_MFA_SECONDS)
    except CustomerPreparationDenied as exc:
        raise Denied from exc
    uid, sid, issuer = _session(identity)
    _change_call(supabase_url, dsn, 'SELECT bri.end_customer_setup(%s,%s,%s,%s,%s,%s)', (customer, uid, sid, issuer, totp, request_id))
    return read_customer_setup(supabase_url, dsn, identity, customer)


def decide_change(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, change: UUID,
                  approve: bool, reason: str | None, request_id: UUID, transport=None) -> dict:
    """Approve or reject another administrator's request. An approved account change is carried out at the sign-in
    provider right away, by this call, and only then recorded in BRI; a temporary password is returned once."""
    args = _writer_args(identity)
    status, outcome, kind, subject = _change_call(
        supabase_url, dsn, 'SELECT * FROM bri.decide_admin_change(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (customer, *args, change, approve, reason, request_id))
    result = {'request_id': str(change), 'status': status, 'outcome': outcome}
    if status != 'approved':
        return result
    return {**result, **_complete_account_change(supabase_url, dsn, identity, customer, change, args, request_id, transport)}


def _complete_account_change(supabase_url, dsn, identity, customer, change, args, request_id, transport) -> dict:
    from bri.api.customer_onboarding import AdministratorAccount, invitations_enabled, provider_admin, temporary_password
    kind, method, account_id, mailbox, first, last, change_required, _ = _change_call(
        supabase_url, dsn, 'SELECT * FROM bri.admin_change_account(%s,%s,%s,%s,%s,%s,%s)', (customer, *args, change, request_id))
    secret, setup, failure = None, None, None
    try:
        admin = provider_admin(supabase_url, transport)
        if method == 'invitation' and not invitations_enabled():
            failure = 'Email onboarding is not available.'
        elif kind == 'member.add':
            account = AdministratorAccount(email=mailbox, first_name=first, last_name=last, method=method)
            if account_id is not None:
                setup = 'existing_account'
            elif method == 'temporary_password':
                secret = temporary_password()
                account_id, setup = admin.create_with_password(account, secret), 'temporary_password'
            else:
                account_id, setup = admin.create_with_password(account, temporary_password()), 'onboarding_email'
        elif not change_required or account_id is None:
            failure = 'The user has already chosen their own password.'
        elif method == 'temporary_password':
            secret = temporary_password()
            admin.set_password(UUID(str(account_id)), secret, True)
            setup = 'temporary_password'
        else:
            setup = 'onboarding_email'  # the setup link is created when the email is sent (deliver_onboarding)
    except Exception:  # provider unavailable or refused: nothing changes in BRI
        failure = 'The sign-in provider did not accept the change.'
        secret = None
    status, outcome, subject = _change_call(
        supabase_url, dsn, 'SELECT * FROM bri.complete_admin_change(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (customer, *args, change, account_id if failure is None else None, failure is None, failure, request_id))
    reply = {'status': status, 'outcome': outcome, 'principal_id': str(subject) if subject else None}
    if status == 'completed':
        reply['setup'] = setup
        if secret:
            reply['temporary_password'] = secret
    return reply


def deliver_onboarding(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, change: UUID,
                       request_id: UUID, transport=None) -> dict:
    """What the website server needs to email the setup link of an approved account change (once)."""
    from datetime import timedelta

    from bri.api.customer_onboarding import invitations_enabled, provider_admin, setup_link_seconds
    if not invitations_enabled():
        raise Invalid('Email onboarding is not available.')
    admin = provider_admin(supabase_url, transport)
    row = _change_call(supabase_url, dsn, 'SELECT * FROM bri.admin_change_delivery(%s,%s,%s,%s,%s,%s,%s)',
                       (customer, *_writer_args(identity), change, request_id))
    if row is None:
        raise NotFound
    account_id, mailbox, first, last, change_required, customer_name, subject = row
    if not change_required:
        raise CustomerConflict
    token = admin.setup_link(UUID(str(account_id)), mailbox)
    lifetime = setup_link_seconds()
    origin = admin.web_origin
    return {'principal_id': str(subject), 'email': mailbox, 'first_name': first or '', 'last_name': last or '',
            'customer_name': customer_name, 'login_url': f'{origin}/login',
            'setup_url': f'{origin}/auth/account-setup?token_hash={token}&type=recovery',
            'expires_at': (datetime.now(UTC) + timedelta(seconds=lifetime)).isoformat(timespec='seconds'),
            'expires_in_hours': round(lifetime / 3600, 1), 'reference': str(request_id)}


def withdraw_change(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, change: UUID,
                    request_id: UUID) -> dict:
    _change_call(supabase_url, dsn, 'SELECT bri.withdraw_admin_change(%s,%s,%s,%s,%s,%s,%s)',
                 (customer, *_writer_args(identity), change, request_id))
    return {'request_id': str(change), 'status': 'withdrawn'}


def count_awaiting(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str) -> int:
    uid, sid, issuer = _session(identity)
    return int(_change_call(supabase_url, dsn, 'SELECT bri.count_admin_changes_awaiting(%s,%s,%s,%s)',
                            (customer, uid, sid, issuer))[0])


PERMISSION_LABELS = {'organisation:read': 'See the organisation', 'knowledge:read': 'Read published knowledge',
                     'knowledge:propose': 'Contribute knowledge', 'knowledge:review': 'Review knowledge',
                     'knowledge:publish': 'Publish knowledge', 'ai_question:ask': 'Ask BRI AI'}
TYPE_LABELS = {'department': 'Department', 'team': 'Team', 'unit': 'Unit'}
METHOD_LABELS = {'invitation': 'Setup email', 'temporary_password': 'Temporary password'}


def _perms(values) -> str:
    return ', '.join(PERMISSION_LABELS.get(v, v) for v in values or []) or 'No permissions'


def describe_change(kind: str, subject: str, target: str, proposed: dict, current: dict, units: dict[str, str]) -> dict:
    """Plain-language title with the configuration before and after the change."""
    role = (current or {}).get('role') or {}
    unit = lambda node: units.get(node or '', node or '—')  # noqa: E731
    if kind == 'role.save':
        before = [{'label': 'Role', 'value': role['name']}, {'label': 'Permissions', 'value': _perms(role['permissions'])}] if role else \
                 [{'label': 'Role', 'value': 'Does not exist yet'}]
        return {'title': f"{'Change' if role else 'Create'} role “{proposed['name']}”", 'before': before,
                'after': [{'label': 'Role', 'value': proposed['name']}, {'label': 'Permissions', 'value': _perms(proposed['permissions'])}]}
    if kind == 'role.delete':
        return {'title': f"Delete role “{role.get('name', target)}”",
                'before': [{'label': 'Role', 'value': role.get('name', target)}, {'label': 'Permissions', 'value': _perms(role.get('permissions'))}],
                'after': [{'label': 'Role', 'value': 'Deleted'}]}
    if kind in ('role.assign', 'role.unassign'):
        where = current.get('unit') or unit(proposed.get('scope_node_id'))
        name = role.get('name', target)
        held = f'{name} in {where}'
        return {'title': f"{'Give' if kind == 'role.assign' else 'Remove'} role “{name}” {'to' if kind == 'role.assign' else 'from'} {subject} in {where}",
                'before': [{'label': f'{subject}', 'value': held if current.get('assigned') else f'Does not have {held}'}],
                'after': [{'label': f'{subject}', 'value': held if kind == 'role.assign' else f'Does not have {held}'},
                          {'label': 'Permissions of the role', 'value': _perms(role.get('permissions'))}]}
    if kind == 'member.add':
        person = f"{proposed['first_name']} {proposed['last_name']}"
        return {'title': f'Add user {person}', 'before': [{'label': 'Account', 'value': 'None in this organisation'}],
                'after': [{'label': 'User', 'value': f"{person} ({proposed['email']})"},
                          {'label': 'Access', 'value': METHOD_LABELS[proposed['method']]},
                          {'label': 'Roles', 'value': 'None until assigned'}]}
    if kind == 'member.credentials':
        return {'title': f'Issue new sign-in details to {subject}', 'before': [{'label': 'Setup', 'value': 'Not completed'}],
                'after': [{'label': 'Sign-in details', 'value': f"New {METHOD_LABELS[proposed['method']].lower()}"}]}
    if kind in ('member.restore', 'admin.restore'):
        what = 'administrator' if kind == 'admin.restore' else 'user'
        return {'title': f'Restore {what} {subject}', 'before': [{'label': 'Status', 'value': 'Suspended'}],
                'after': [{'label': 'Status', 'value': 'Active'}]}
    if kind == 'admin.appoint':
        return {'title': f'Appoint {subject} as administrator', 'before': [{'label': 'Administrative authority', 'value': 'None'}],
                'after': [{'label': 'Administrative authority', 'value': 'Administrator, after confirming with their own authenticator'},
                          {'label': 'Access to information', 'value': 'Unchanged: only through roles'}]}
    if kind == 'admin.remove':
        return {'title': f'Remove administrator authority from {subject}',
                'before': [{'label': 'Administrative authority', 'value': 'Administrator' + (' (eligible to approve)' if current.get('eligible') else '')}],
                'after': [{'label': 'Administrative authority', 'value': 'None (stays a user with their roles)'}]}
    if kind in ('structure.create', 'structure.update', 'structure.delete'):
        node = (current or {}).get('unit') or {}
        if kind == 'structure.create':
            return {'title': f"Add {TYPE_LABELS.get(proposed['node_type'], 'unit').lower()} “{proposed['name']}”",
                    'before': [{'label': 'Unit', 'value': 'Does not exist yet'}],
                    'after': [{'label': 'Unit', 'value': f"{proposed['name']} ({TYPE_LABELS.get(proposed['node_type'], '')})"},
                              {'label': 'Part of', 'value': unit(proposed['parent_node_id'])}]}
        old = [{'label': 'Unit', 'value': f"{node.get('name')} ({TYPE_LABELS.get(node.get('node_type'), 'Organisation')})"},
               {'label': 'Part of', 'value': unit(node.get('parent_node_id')) if node.get('parent_node_id') else '—'}]
        if kind == 'structure.delete':
            return {'title': f"Remove unit “{node.get('name', target)}”", 'before': old, 'after': [{'label': 'Unit', 'value': 'Removed'}]}
        return {'title': f"Change unit “{node.get('name', target)}”", 'before': old,
                'after': [{'label': 'Unit', 'value': f"{proposed['name']} ({TYPE_LABELS.get(proposed['node_type'], 'Organisation')})"},
                          {'label': 'Part of', 'value': unit(proposed.get('parent_node_id')) if proposed.get('parent_node_id') else '—'}]}
    return {'title': 'Administrative change', 'before': [], 'after': []}


def action_details(kind: str, subject: str, target: str, proposed: dict, current: dict, units: dict[str, str]) -> tuple[str, str]:
    """Short action type and details for the administrative history ("Create department", "Finance"). Roles and units
    are named as they were when the request was made (the stored snapshot or the proposal), never by a later name."""
    proposed, current = proposed or {}, current or {}
    role = current.get('role') or {}
    node = current.get('unit') if isinstance(current.get('unit'), dict) else {}
    kind_of = lambda t: TYPE_LABELS.get(t or '', 'unit').lower()  # noqa: E731
    if kind == 'role.save':
        return ('Change role' if role else 'Create role'), (
            f"{role['name']} → {proposed['name']}" if role and role.get('name') != proposed.get('name') else proposed.get('name', ''))
    if kind == 'role.delete':
        return 'Delete role', role.get('name', target)
    if kind in ('role.assign', 'role.unassign'):
        where = current.get('unit') if isinstance(current.get('unit'), str) else units.get(proposed.get('scope_node_id') or '', '')
        name = role.get('name', target)
        return ('Assign role', f'{name} to {subject}' + (f' in {where}' if where else '')) if kind == 'role.assign' else \
               ('Remove role', f'{name} from {subject}' + (f' in {where}' if where else ''))
    if kind == 'member.add':
        return 'Add user', f"{proposed.get('first_name', '')} {proposed.get('last_name', '')} ({proposed.get('email', '')}), " \
                           f"{METHOD_LABELS.get(proposed.get('method'), '').lower()}"
    if kind == 'member.credentials':
        return 'Issue new sign-in details', f"{subject}: new {METHOD_LABELS.get(proposed.get('method'), '').lower()}"
    if kind == 'member.restore':
        return 'Restore user', subject
    if kind == 'admin.restore':
        return 'Restore administrator', subject
    if kind == 'admin.appoint':
        return 'Appoint administrator', subject
    if kind == 'admin.remove':
        return 'Remove administrator', subject
    if kind == 'structure.create':
        return f"Create {kind_of(proposed.get('node_type'))}", proposed.get('name', '')
    if kind == 'structure.update':
        old = node.get('name', target)
        new = proposed.get('name', old)
        return f"Change {kind_of(node.get('node_type') or proposed.get('node_type'))}", (f'{old} → {new}' if new != old else old)
    if kind == 'structure.delete':
        return f"Remove {kind_of(node.get('node_type'))}", node.get('name', target)
    return 'Administrative change', ''


def read_changes(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, units: dict[str, str],
                 limit: int = 200) -> dict:
    uid, sid, issuer = _session(identity)
    rows = _change_call(supabase_url, dsn, 'SELECT * FROM bri.read_admin_changes(%s,%s,%s,%s,%s)',
                        (customer, uid, sid, issuer, limit), fetch='all')
    people = read_people(supabase_url, dsn, identity, customer)['people']
    names = {p['principal_id']: (f"{p['first_name']} {p['last_name']}".strip() or p['email'] or 'Unknown') for p in people}
    me = next((p['principal_id'] for p in people if p['is_self']), None)
    eligible_me = next((p.get('eligible', False) for p in people if p['is_self']), False)
    out = []
    for (rid, kind, subject, target, proposed, current, by, at, expires, status, reviewer, decided, reason, outcome,
         completed, batch, batch_title, depends, waived, submitted) in rows:
        subject_name = names.get(str(subject), 'a user') if subject else ''
        action, details = action_details(kind, subject_name, target, proposed, current, units)
        out.append({'request_id': str(rid), 'kind': kind, 'target': target, **describe_change(kind, subject_name, target, proposed, current, units),
                    'action': action, 'details': details,
                    'subject': subject_name or None, 'requested_by': names.get(str(by), 'An administrator'),
                    'requested_by_me': str(by) == me, 'requested_at': _iso(at), 'expires_at': _iso(expires),
                    'status': status, 'reviewed_by': names.get(str(reviewer)) if reviewer else None,
                    'decided_at': _iso(decided), 'rejection_reason': reason, 'outcome': outcome, 'completed_at': _iso(completed),
                    'can_decide': status == 'pending' and str(by) != me and bool(eligible_me),
                    'self_change': bool(subject) and str(subject) == str(by),
                    'about_me': bool(subject) and str(subject) == me,
                    'batch_id': str(batch) if batch else None, 'batch_title': batch_title,
                    # Drafts carry their proposal so the author can use planned roles and units in the same batch.
                    'proposed': proposed if status == 'draft' and kind in ('role.save', 'structure.create') else None,
                    'depends_on': [str(d) for d in depends or []], 'setup_mode': bool(waived), 'submitted_at': _iso(submitted)})
    batches = _change_call(supabase_url, dsn, 'SELECT * FROM bri.read_admin_batches(%s,%s,%s,%s)', (customer, uid, sid, issuer), fetch='all')
    return {'requests': out, 'can_approve': bool(eligible_me),
            'batches': [{'batch_id': str(b), 'title': title, 'mine': str(by) == me, 'created_at': _iso(at), 'status': st,
                         'submitted_at': _iso(sub)} for b, title, by, at, st, sub in batches],
            'setup': read_customer_setup(supabase_url, dsn, identity, customer),
            'eligible_administrators': sum(1 for p in people if p.get('eligible'))}


ADMIN_EVENT_LABELS = {
    'tenant.change.requested': 'Change requested', 'tenant.change.approved': 'Change approved',
    'tenant.change.rejected': 'Change rejected', 'tenant.change.withdrawn': 'Request withdrawn',
    'tenant.change.completed': 'Change applied', 'tenant.change.failed': 'Change not applied',
    'tenant.change.setup_applied': 'Applied during organisation setup', 'tenant.setup_mode.ended': 'Organisation setup mode ended',
    'platform.customer.setup_mode_enabled': 'Organisation setup mode activated by Black Raven Studios',
    'platform.customer.setup_mode_ended': 'Organisation setup mode ended by Black Raven Studios',
    'tenant.member.added': 'User added', 'tenant.member.suspended': 'User suspended', 'tenant.member.restored': 'User restored',
    'tenant.member.credentials_issued': 'New sign-in details issued',
    'tenant.role.saved': 'Role saved', 'tenant.role.deleted': 'Role deleted', 'tenant.role.assigned': 'Role assigned',
    'tenant.role.unassigned': 'Role removed', 'tenant.structure.changed': 'Organisation structure changed',
    'tenant.client_admin.appointed': 'Administrator appointed', 'tenant.client_admin.removed': 'Administrator authority removed',
    'tenant.client_admin.restored': 'Administrator restored', 'tenant.client_admin.suspended': 'Administrator suspended',
    'tenant.client_admin.confirmed': 'Administrator confirmed',
    'platform.customer.module_enabled': 'Module enabled by Black Raven Studios',
    'platform.customer.module_disabled': 'Module disabled by Black Raven Studios',
    'platform.client.activated': 'Organisation activated',
    'platform.client_admin.prepared': 'Administrator prepared by Black Raven Studios',
    'platform.client_admin.suspended': 'Administrator suspended by Black Raven Studios',
    'platform.client_admin.recovery_prepared': 'Replacement administrator prepared by Black Raven Studios',
}


def read_admin_audit(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, limit: int = 100) -> list[dict]:
    uid, sid, issuer = _session(identity)
    rows = _admin_call(supabase_url, dsn, 'SELECT * FROM bri.read_customer_admin_audit(%s,%s,%s,%s,%s)',
                       (customer, uid, sid, issuer, limit), fetch='all')
    return [{'event_id': str(e), 'at': _iso(at), 'type': t, 'label': ADMIN_EVENT_LABELS.get(t, 'Administrative change'),
             'outcome': o, 'actor_principal_id': str(a) if a else None, 'subject_principal_id': str(s) if s else None,
             'request_id': str(q) if q else None}
            for e, at, t, o, a, s, q in rows]


# ---------------------------------------------------------------- organisation structure
class NodeChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=120)
    node_type: str = Field(pattern=r'^(department|team|unit)$')
    parent_node_id: str = Field(min_length=1, max_length=128)

    @field_validator('name')
    @classmethod
    def plain(cls, value: str) -> str:
        return _plain(value, 120)


def is_customer_administrator(principal: Principal, tenant_id: str) -> bool:
    return (tenant_id, 'admin') in principal.role_bindings and not principal.platform_superadmin


def read_tree(session: TenantSession) -> list[dict]:
    rows = session.connection.execute(
        'SELECT node_id, node_type, display_name, parent_node_id FROM bri.org_nodes WHERE tenant_id=%s ORDER BY display_name',
        (session.tenant_id,)).fetchall()
    return [{'node_id': n, 'node_type': t, 'name': d, 'parent_node_id': p} for n, t, d, p in rows]


def _children(tree: list[dict]) -> dict[str | None, list[str]]:
    out: dict[str | None, list[str]] = {}
    for node in tree:
        out.setdefault(node['parent_node_id'], []).append(node['node_id'])
    return out


def descendants(tree: list[dict], roots: Iterable[str]) -> set[str]:
    children = _children(tree)
    seen: set[str] = set()
    stack = list(roots)
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(children.get(node, []))
    return seen


# ---------------------------------------------------------------- knowledge library
class LibraryDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=MAX_BODY_CHARS)
    category: str
    scope_node_id: str = Field(min_length=1, max_length=128)

    @field_validator('title')
    @classmethod
    def plain_title(cls, value: str) -> str:
        return _plain(value, 200)

    @field_validator('body')
    @classmethod
    def clean_body(cls, value: str) -> str:
        value = value.replace('\r\n', '\n').replace('\r', '\n')
        value = ''.join(ch for ch in value if ch in '\n\t' or unicodedata.category(ch) != 'Cc').strip()
        if not value:
            raise ValueError('empty')
        return value

    @field_validator('category')
    @classmethod
    def known_category(cls, value: str) -> str:
        if value not in CATEGORIES:
            raise ValueError('unknown category')
        return value


class LibraryUpload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    file_name: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1, max_length=(MAX_UPLOAD_BYTES * 4) // 3 + 8)
    title: str | None = Field(default=None, max_length=200)
    category: str
    scope_node_id: str = Field(min_length=1, max_length=128)


class LibraryDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    comment: str | None = Field(default=None, max_length=1000)


SUPPORTED_UPLOADS = {
    '.txt': 'text/plain', '.md': 'text/markdown',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.pdf': 'application/pdf',
}


def extract_text(file_name: str, data: bytes) -> tuple[str, str]:
    """Text of a supported document. Unsupported or unreadable files are refused, never guessed."""
    suffix = os.path.splitext(file_name.lower())[1]
    media = SUPPORTED_UPLOADS.get(suffix)
    if media is None:
        raise Invalid('This file type is not supported. Upload a .txt, .md, .docx or .pdf file.')
    if len(data) > MAX_UPLOAD_BYTES:
        raise Invalid('The file is larger than 5 MB.')
    try:
        if suffix in ('.txt', '.md'):
            text = data.decode('utf-8-sig')
        elif suffix == '.docx':
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                info = archive.getinfo('word/document.xml')
                if info.file_size > 20 * 1024 * 1024:
                    raise Invalid('The document is too large to read.')
                root = ElementTree.fromstring(archive.read(info))
            ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            paragraphs = [''.join(t.text or '' for t in p.iter(f'{ns}t')) for p in root.iter(f'{ns}p')]
            text = '\n'.join(paragraphs)
        else:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise Invalid('Password-protected PDF files cannot be read.')
            text = '\n\n'.join((page.extract_text() or '') for page in reader.pages[:200])
    except Invalid:
        raise
    except Exception as exc:  # noqa: BLE001 -- any parser failure is an unreadable file, reported as such
        raise Invalid('The file could not be read. Check that it is a valid document.') from exc
    text = '\n'.join(line.rstrip() for line in text.replace('\r\n', '\n').split('\n'))
    text = re.sub(r'\n{3,}', '\n\n', ''.join(ch for ch in text if ch in '\n\t' or unicodedata.category(ch) != 'Cc')).strip()
    if not text:
        raise Invalid('No readable text was found in this file. Scanned documents are not supported.')
    if len(text) > MAX_BODY_CHARS:
        raise Invalid('The document text is longer than 200,000 characters.')
    return text, media


class Library:
    """Library actions inside one guarded tenant transaction, for one principal."""

    def __init__(self, session: TenantSession, principal: Principal):
        if principal.platform_superadmin or len(principal.tenant_ids) != 1 or session.tenant_id not in principal.tenant_ids:
            raise Denied
        self.session, self.principal, self.tenant = session, principal, session.tenant_id
        self.tree = read_tree(session)
        self.names = {n['node_id']: n['name'] for n in self.tree}

    @property
    def actor(self) -> str:
        return self.principal.subject_id

    def covered(self, action: str) -> set[str]:
        roots = [g.scope_id for g in self.principal.grants if g.tenant_id == self.tenant and g.action == action and g.scope_id]
        return descendants(self.tree, roots)

    def can(self, action: str, scope: str) -> bool:
        return scope in self.covered(action)

    def _record(self, record_id: str, lock: bool = False):
        try:
            rid = str(UUID(record_id))
        except ValueError as exc:
            raise NotFound from exc
        row = self.session.connection.execute(
            'SELECT record_id, scope_node_id, category, owner_principal_id, status, current_version, published_version, '
            'submitted_by, created_at, updated_at FROM bri.library_records WHERE tenant_id=%s AND record_id=%s'
            + (' FOR UPDATE' if lock else ''), (self.tenant, rid)).fetchone()
        if row is None:
            raise NotFound
        return row

    def _visible(self, row, workflow_scopes: set[str], read_scopes: set[str]) -> str | None:
        """'workflow' (all versions), 'published' (published version only) or None.

        The author and editors (knowledge:propose) see work in progress; reviewers and publishers see a record's
        workflow once it has been submitted; everyone else with read access sees only the published version."""
        _, scope, _, owner, status, _, published, *_ = row
        if str(owner) == self.actor or scope in self.covered('knowledge:propose'):
            return 'workflow'
        if scope in workflow_scopes and status not in ('draft', 'rejected'):
            return 'workflow'
        if published is not None and status not in ('withdrawn', 'archived') and scope in read_scopes:
            return 'published'
        return None

    def _event(self, record_id, version: int, action: str, comment: str | None = None) -> None:
        self.session.connection.execute(
            'INSERT INTO bri.library_events(tenant_id,record_id,version,action,actor_principal_id,comment) VALUES (%s,%s,%s,%s,%s,%s)',
            (self.tenant, record_id, version, action, self.actor, comment))

    def _version(self, record_id, version: int, draft_title: str, body: str, kind: str, file_name: str | None, media: str | None):
        self.session.connection.execute(
            'INSERT INTO bri.library_versions(tenant_id,record_id,version,title,body,source_kind,file_name,media_type,content_sha256,created_by) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (self.tenant, record_id, version, draft_title, body, kind, file_name, media,
             hashlib.sha256(body.encode('utf-8')).hexdigest(), self.actor))

    # -- reads
    def list(self, q: str | None = None, category: str | None = None, scope: str | None = None, status: str | None = None) -> list[dict]:
        workflow = self.covered('knowledge:propose') | self.covered('knowledge:review') | self.covered('knowledge:publish')
        read = self.covered('knowledge:read')
        rows = self.session.connection.execute(
            'SELECT r.record_id, r.scope_node_id, r.category, r.owner_principal_id, r.status, r.current_version, '
            'r.published_version, r.submitted_by, r.created_at, r.updated_at, cv.title, pv.title, cv.source_kind, '
            'left(coalesce(pv.body, cv.body), 400), cv.body, pv.body '
            'FROM bri.library_records r JOIN bri.library_versions cv ON (cv.tenant_id,cv.record_id,cv.version)=(r.tenant_id,r.record_id,r.current_version) '
            'LEFT JOIN bri.library_versions pv ON (pv.tenant_id,pv.record_id,pv.version)=(r.tenant_id,r.record_id,r.published_version) '
            'WHERE r.tenant_id=%s ORDER BY r.updated_at DESC LIMIT 1000', (self.tenant,)).fetchall()
        needle = (q or '').strip().lower()
        out = []
        for row in rows:
            view = self._visible(row[:10], workflow, read)
            if view is None:
                continue
            title = row[10] if view == 'workflow' else row[11]
            body = row[14] if view == 'workflow' else row[15]
            shown_status = row[4] if view == 'workflow' else 'published'
            if category and row[2] != category or scope and row[1] not in descendants(self.tree, [scope]) or status and shown_status != status:
                continue
            if needle and needle not in (title or '').lower() and needle not in (body or '').lower():
                continue
            out.append({'record_id': str(row[0]), 'title': title, 'category': row[2], 'scope_node_id': row[1],
                        'scope_name': self.names.get(row[1], ''), 'status': shown_status, 'source_kind': row[12],
                        'excerpt': (body or '')[:240], 'updated_at': _iso(row[9]), 'mine': str(row[3]) == self.actor})
        return out

    def detail(self, record_id: str) -> dict:
        row = self._record(record_id)
        workflow = self.covered('knowledge:propose') | self.covered('knowledge:review') | self.covered('knowledge:publish')
        view = self._visible(row, workflow, self.covered('knowledge:read'))
        if view is None:
            raise NotFound
        rid, scope, category, owner, status, current, published, submitted_by, created, updated = row
        versions = self.session.connection.execute(
            'SELECT version, title, body, source_kind, file_name, media_type, content_sha256, created_by, created_at '
            'FROM bri.library_versions WHERE tenant_id=%s AND record_id=%s ORDER BY version', (self.tenant, rid)).fetchall()
        shown = current if view == 'workflow' else published
        version = next(v for v in versions if v[0] == shown)
        events = self.session.connection.execute(
            'SELECT action, version, actor_principal_id, comment, occurred_at FROM bri.library_events '
            'WHERE tenant_id=%s AND record_id=%s ORDER BY occurred_at, event_id', (self.tenant, rid)).fetchall() if view == 'workflow' else []
        mine = str(owner) == self.actor
        actions = []
        if view == 'workflow':
            if (mine or self.can('knowledge:propose', scope)) and status in ('draft', 'rejected', 'published', 'withdrawn', 'approved'):
                actions.append('edit')
            if (mine or self.can('knowledge:propose', scope)) and status in ('draft', 'rejected'):
                actions.append('submit')
            if self.can('knowledge:review', scope) and status == 'in_review' and str(submitted_by) != self.actor:
                actions += ['approve', 'reject']
            if self.can('knowledge:publish', scope) and status == 'approved':
                actions.append('publish')
            if self.can('knowledge:publish', scope) and published is not None and status not in ('withdrawn', 'archived'):
                actions.append('withdraw')
            if self.can('knowledge:publish', scope) and status != 'archived':
                actions.append('archive')
            if self.can('knowledge:publish', scope) and status == 'archived':
                actions.append('restore')
        return {'record_id': str(rid), 'title': version[1], 'body': version[2], 'category': category, 'scope_node_id': scope,
                'scope_name': self.names.get(scope, ''), 'status': status if view == 'workflow' else 'published',
                'version': shown, 'published_version': published if view == 'workflow' else shown,
                'source': {'kind': version[3], 'file_name': version[4], 'media_type': version[5], 'sha256': version[6]},
                'owner_is_me': mine, 'created_at': _iso(created), 'updated_at': _iso(updated),
                'history': [{'action': a, 'version': v, 'by_me': str(p) == self.actor, 'comment': c, 'at': _iso(at)}
                            for a, v, p, c, at in events],
                'versions': [{'version': v[0], 'title': v[1], 'source_kind': v[3], 'file_name': v[4], 'at': _iso(v[8])}
                             for v in versions] if view == 'workflow' else [],
                'actions': actions}

    # -- writes
    def create(self, draft: LibraryDraft, *, kind: str = 'manual', file_name: str | None = None, media: str | None = None) -> dict:
        if not self.can('knowledge:propose', draft.scope_node_id):
            raise Denied
        rid = str(uuid4())
        self.session.connection.execute(
            'INSERT INTO bri.library_records(tenant_id,record_id,scope_node_id,category,owner_principal_id) VALUES (%s,%s,%s,%s,%s)',
            (self.tenant, rid, draft.scope_node_id, draft.category, self.actor))
        self._version(rid, 1, draft.title, draft.body, kind, file_name, media)
        self._event(rid, 1, 'created')
        return self.detail(rid)

    def upload(self, upload: LibraryUpload) -> dict:
        try:
            data = base64.b64decode(upload.content_base64, validate=True)
        except ValueError as exc:
            raise Invalid('The file could not be read.') from exc
        name = os.path.basename(upload.file_name.replace('\\', '/'))
        text, media = extract_text(name, data)
        title = upload.title or os.path.splitext(name)[0].replace('_', ' ').replace('-', ' ').strip() or 'Uploaded document'
        draft = LibraryDraft(title=title[:200], body=text, category=upload.category, scope_node_id=upload.scope_node_id)
        return self.create(draft, kind='document', file_name=_plain(name, 200), media=media)

    def edit(self, record_id: str, draft: LibraryDraft) -> dict:
        row = self._record(record_id, lock=True)
        rid, scope, _, owner, status, current, published, *_ = row
        if not (str(owner) == self.actor or self.can('knowledge:propose', scope)) or not self.can('knowledge:propose', draft.scope_node_id):
            raise Denied
        if status in ('in_review', 'archived'):
            raise CustomerConflict
        if published is not None and draft.scope_node_id != scope:
            raise Invalid('Withdraw published knowledge before moving it to another unit.')
        version = current + 1
        self._version(rid, version, draft.title, draft.body, 'manual', None, None)
        self.session.connection.execute(
            'UPDATE bri.library_records SET current_version=%s, status=%s, category=%s, scope_node_id=%s, submitted_by=NULL '
            'WHERE tenant_id=%s AND record_id=%s',
            (version, 'draft', draft.category, draft.scope_node_id, self.tenant, rid))
        self._event(rid, version, 'edited')
        return self.detail(str(rid))

    def transition(self, record_id: str, action: str, decision: LibraryDecision | None = None) -> dict:
        row = self._record(record_id, lock=True)
        rid, scope, _, owner, status, current, published, submitted_by, *_ = row
        comment = (decision.comment or '').strip() or None if decision else None
        mine = str(owner) == self.actor
        rules = {
            'submit': (('draft', 'rejected'), mine or self.can('knowledge:propose', scope), 'in_review'),
            'approve': (('in_review',), self.can('knowledge:review', scope) and str(submitted_by) != self.actor, 'approved'),
            'reject': (('in_review',), self.can('knowledge:review', scope) and str(submitted_by) != self.actor, 'rejected'),
            'publish': (('approved',), self.can('knowledge:publish', scope), 'published'),
            'withdraw': (('published', 'draft', 'in_review', 'approved', 'rejected'), self.can('knowledge:publish', scope) and published is not None, 'withdrawn'),
            'archive': (('draft', 'in_review', 'approved', 'rejected', 'published', 'withdrawn'), self.can('knowledge:publish', scope), 'archived'),
            'restore': (('archived',), self.can('knowledge:publish', scope), 'draft'),
        }
        if action not in rules:
            raise NotFound
        allowed_from, permitted, target = rules[action]
        if not permitted:
            raise Denied
        if status not in allowed_from:
            raise CustomerConflict
        if action == 'reject' and not comment:
            raise Invalid('Explain why the knowledge is rejected.')
        publish_version = current if action == 'publish' else (None if action in ('withdraw', 'archive') else published)
        self.session.connection.execute(
            'UPDATE bri.library_records SET status=%s, published_version=%s, submitted_by=%s WHERE tenant_id=%s AND record_id=%s',
            (target, publish_version, self.actor if action == 'submit' else (None if action == 'restore' else submitted_by),
             self.tenant, rid))
        self._event(rid, current, {'submit': 'submitted', 'approve': 'approved', 'reject': 'rejected', 'publish': 'published',
                                   'withdraw': 'withdrawn', 'archive': 'archived', 'restore': 'restored'}[action], comment)
        return self.detail(str(rid))

    # -- evidence for search and BRI AI: published versions the caller may read
    def published_evidence(self) -> list[dict]:
        read = self.covered('knowledge:read')
        if not read:
            return []
        rows = self.session.connection.execute(
            'SELECT r.record_id, r.scope_node_id, v.version, v.title, v.body, v.content_sha256, v.source_kind, v.file_name '
            'FROM bri.library_records r JOIN bri.library_versions v ON (v.tenant_id,v.record_id,v.version)=(r.tenant_id,r.record_id,r.published_version) '
            'WHERE r.tenant_id=%s AND r.published_version IS NOT NULL AND r.status NOT IN (%s,%s) AND r.scope_node_id = ANY(%s)',
            (self.tenant, 'withdrawn', 'archived', sorted(read))).fetchall()
        return [{'record_id': str(r), 'scope_node_id': s, 'version': v, 'title': t, 'body': b, 'sha256': h,
                 'source_kind': k, 'file_name': f} for r, s, v, t, b, h, k, f in rows]


def library_error_status(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, Denied):
        return 403, 'You do not have permission for this action.'
    if isinstance(exc, NotFound):
        return 404, 'Not found.'
    if isinstance(exc, CustomerConflict):
        return 409, 'This action is not possible in the current state.'
    if isinstance(exc, Invalid):
        return 422, exc.message
    return 503, 'Temporarily unavailable.'


def json_bytes(value) -> bytes:
    return json.dumps(value).encode()
