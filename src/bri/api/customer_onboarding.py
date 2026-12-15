"""Release 2: customer administrator account provisioning (server only).

The platform administrator enters name and email; BRI resolves or creates the sign-in account at the
provider (Supabase Auth admin API) and prepares it as a pending customer administrator. Order of operations:

1. database gate (bri.authorise_customer_admin_provisioning): platform authority, 60-minute TOTP, customer not
   active, and for every mailbox whether an email account exists; accounts already bound to BRI are refused;
2. provider: existing accounts are used as they are (credentials never touched); new accounts are created with
   a generated password (app_metadata.bri_password_change_required=true). For the temporary-password method it is
   returned once; for the email method it is never disclosed and the administrator sets a password from the
   single-use setup link in the BRI onboarding emails;
3. database: bri.prepare_customer_admins binds the accounts as pending administrators (audited).

Onboarding emails (0012): BRI issues a single-use, expiring account setup link through the provider's admin
link generator (which sends nothing itself) for a pending administrator whose account still has to set its own
password; the website server sends the two BRI emails through the BRS mail server and reports whether the mail
server accepted them. Issuing and the sending outcome are audited without addresses, tokens or links. A new
link replaces the previous one at the provider.

Temporary passwords and setup links are returned once in API responses (no-store) and are never logged or stored
by BRI. The account owner sets their own password through POST /v1/account/initial-password before
self-confirmation (the database refuses confirmation otherwise).
Runtime gates: BRI_CUSTOMER_ONBOARDING=qualified (0011 installed), BRI_SUPABASE_ADMIN_KEY (sealed secret key);
onboarding emails additionally BRI_ADMIN_INVITATIONS=qualified (0012 installed, BRS mail configured).
"""
import json
import os
import secrets
import string
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import httpx
import psycopg
from pydantic import BaseModel, ConfigDict, Field, field_validator

from bri.api.authentication import AuthenticatedIdentity
from bri.api.customer_administration import (
    PLATFORM_LIFECYCLE_MFA_SECONDS, CustomerConflict, CustomerPreparationDenied, _dedicated, _totp)
from bri.api.database import DatabaseUnavailable

FLAG = 'bri_password_change_required'
NAME = r'^[^\x00-\x1f\x7f]{1,80}$'


class OnboardingUnavailable(Exception):
    """Provisioning is not configured here (flags or provider key missing)."""


class ProviderRefused(Exception):
    """The provider refused an account operation; nothing is reported as done for that account."""


class AdministratorAccount(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    first_name: str = Field(min_length=1, max_length=80, pattern=NAME)
    last_name: str = Field(min_length=1, max_length=80, pattern=NAME)
    method: Literal['invitation', 'temporary_password']

    @field_validator('first_name', 'last_name', 'email')
    @classmethod
    def plain(cls, value: str) -> str:
        if any(unicodedata.category(ch) in {'Cc', 'Cf', 'Zl', 'Zp'} for ch in value):
            raise ValueError('unsupported characters')
        return value.strip()


class AdministratorProvisioning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    administrators: list[AdministratorAccount] = Field(min_length=1, max_length=20)

    @field_validator('administrators')
    @classmethod
    def distinct(cls, value: list[AdministratorAccount]) -> list[AdministratorAccount]:
        if len({a.email.lower() for a in value}) != len(value):
            raise ValueError('each administrator needs a different email address')
        return value


class OnboardingOutcome(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reference: UUID
    outcome: Literal['submitted', 'failed']


class InitialPassword(BaseModel):
    model_config = ConfigDict(extra='forbid')
    password: str = Field(min_length=12, max_length=128)


def onboarding_enabled() -> bool:
    return os.environ.get('BRI_CUSTOMER_ONBOARDING') == 'qualified' and bool(os.environ.get('BRI_SUPABASE_ADMIN_KEY'))


def invitations_enabled() -> bool:
    return onboarding_enabled() and os.environ.get('BRI_ADMIN_INVITATIONS') == 'qualified'


def temporary_password(length: int = 20) -> str:
    """Generated server-side; contains lower, upper, digit and symbol so any provider policy accepts it."""
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, '!#%+-=?@_')
    alphabet = ''.join(groups)
    while True:
        value = ''.join(secrets.choice(alphabet) for _ in range(length))
        if all(any(ch in group for ch in value) for group in groups):
            return value


def strong_enough(password: str) -> bool:
    return (len(password) >= 12 and any(c.islower() for c in password) and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password) and not any(unicodedata.category(c)[0] == 'C' for c in password))


class ProviderAdmin:
    """Minimal Supabase Auth admin client: create, update, read one account and issue its setup link. Responses are reduced
    to the fields BRI needs; bodies are never logged."""

    def __init__(self, supabase_url: str, key: str, web_origin: str, transport: httpx.BaseTransport | None = None):
        self.base = supabase_url.rstrip('/') + '/auth/v1'
        self.headers = {'apikey': key, 'authorization': f'Bearer {key}', 'content-type': 'application/json'}
        self.web_origin = web_origin.rstrip('/')
        self.transport = transport

    def _call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        try:
            options = {'transport': self.transport} if self.transport is not None else {}
            with httpx.Client(timeout=10, follow_redirects=False, **options) as client:
                response = client.request(method, self.base + path, headers=self.headers, params=params,
                                          content=None if body is None else json.dumps(body))
        except httpx.HTTPError as exc:
            raise ProviderRefused('provider unreachable') from exc
        if response.status_code >= 300:
            raise ProviderRefused(f'provider status {response.status_code}')
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderRefused('provider response unreadable') from exc
        user = data.get('user', data) if isinstance(data, dict) else None
        if not isinstance(user, dict):
            raise ProviderRefused('provider response unreadable')
        return user

    @staticmethod
    def _id(user: dict, email: str | None = None) -> UUID:
        try:
            uid = UUID(str(user['id']))
        except (KeyError, ValueError) as exc:
            raise ProviderRefused('provider response without account') from exc
        if email is not None and str(user.get('email', '')).lower() != email.lower():
            raise ProviderRefused('provider returned a different account')
        return uid

    def create_with_password(self, account: AdministratorAccount, password: str) -> UUID:
        user = self._call('POST', '/admin/users', {
            'email': account.email, 'password': password, 'email_confirm': True,
            'user_metadata': {'first_name': account.first_name, 'last_name': account.last_name},
            'app_metadata': {FLAG: True}})
        return self._id(user, account.email)

    def setup_link(self, uid: UUID, email: str) -> str:
        """A single-use recovery token for this account (nothing is sent by the provider). Only the hashed token
        is kept; the e-mail one-time code and the provider's own action link are discarded."""
        try:
            options = {'transport': self.transport} if self.transport is not None else {}
            with httpx.Client(timeout=10, follow_redirects=False, **options) as client:
                response = client.post(self.base + '/admin/generate_link', headers=self.headers,
                                       content=json.dumps({'type': 'recovery', 'email': email}))
        except httpx.HTTPError as exc:
            raise ProviderRefused('provider unreachable') from exc
        if response.status_code >= 300:
            raise ProviderRefused(f'provider status {response.status_code}')
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderRefused('provider response unreadable') from exc
        props = data.get('properties') if isinstance(data, dict) and isinstance(data.get('properties'), dict) else data
        user = data.get('user', data) if isinstance(data, dict) else None
        token = props.get('hashed_token') if isinstance(props, dict) else None
        if not isinstance(user, dict) or self._id(user, email) != uid or not isinstance(token, str) \
                or not 16 <= len(token) <= 256 or not all(ch in string.hexdigits + '-_' for ch in token):
            raise ProviderRefused('provider returned no usable setup link')
        return token

    def set_password(self, uid: UUID, password: str, change_required: bool) -> None:
        self._id(self._call('PUT', f'/admin/users/{uid}', {'password': password, 'app_metadata': {FLAG: change_required}}))

    def read(self, uid: UUID) -> dict:
        return self._call('GET', f'/admin/users/{uid}')


def provider_admin(supabase_url: str, transport: httpx.BaseTransport | None = None) -> ProviderAdmin:
    key = os.environ.get('BRI_SUPABASE_ADMIN_KEY', '')
    origin = os.environ.get('BRI_WEB_ORIGIN', 'https://bri.brstudios.nl')
    if not onboarding_enabled() or not key:
        raise OnboardingUnavailable
    return ProviderAdmin(supabase_url, key, origin, transport)


def _session_args(identity: AuthenticatedIdentity) -> tuple:
    return (UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer,
            _totp(identity, PLATFORM_LIFECYCLE_MFA_SECONDS))


def provision_administrators(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str,
                             payload: AdministratorProvisioning, request_id: UUID,
                             transport: httpx.BaseTransport | None = None) -> list[dict]:
    admin = provider_admin(supabase_url, transport)
    if any(a.method == 'invitation' for a in payload.administrators) and not invitations_enabled():
        raise OnboardingUnavailable
    uid, sid, issuer, totp = _session_args(identity)
    mailboxes = [a.email for a in payload.administrators]
    # 1. database gate before anything is created at the provider
    try:
        with _dedicated(supabase_url, dsn) as conn:
            rows = conn.execute('SELECT * FROM bri.authorise_customer_admin_provisioning(%s,%s,%s,%s,%s,%s)',
                                (customer, uid, sid, issuer, totp, mailboxes)).fetchall()
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer preparation unavailable') from exc
    existing = {mailbox.lower(): account for mailbox, account in rows}
    # 2. provider accounts (existing ones are used unchanged)
    results, targets = [], []
    for account in payload.administrators:
        found = existing.get(account.email.lower())
        secret = None
        if found is not None:
            account_id, setup = UUID(str(found)), 'existing_account'
        elif account.method == 'temporary_password':
            secret = temporary_password()
            account_id, setup = admin.create_with_password(account, secret), 'temporary_password'
        else:  # email onboarding: a password nobody knows; the administrator sets their own from the setup link
            account_id, setup = admin.create_with_password(account, temporary_password()), 'onboarding_email'
        targets.append({'auth_user_id': str(account_id), 'mailbox': account.email})
        results.append({'email': account.email, 'first_name': account.first_name, 'last_name': account.last_name,
                        'setup': setup, **({'temporary_password': secret} if secret else {})})
    # 3. bind as pending administrators (one audited transaction)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT bri.prepare_customer_admins(%s,%s,%s,%s,%s,%s::jsonb,%s)',
                               (customer, uid, sid, issuer, totp, json.dumps(targets), request_id)).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer preparation unavailable') from exc
    if row is None or len(row[0]) != len(results):
        raise DatabaseUnavailable('customer preparation returned no receipt')
    for result, principal in zip(results, row[0]):
        result['principal_id'] = str(principal)
    return results


def _account_for(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, subject: UUID):
    uid, sid, issuer, totp = _session_args(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT * FROM bri.customer_admin_account_for_provisioning(%s,%s,%s,%s,%s,%s)',
                               (customer, uid, sid, issuer, totp, subject)).fetchone()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer administrator account unavailable') from exc
    if row is None:
        raise CustomerPreparationDenied
    return row  # auth_user_id, mailbox, password_change_required, last_sign_in_at


def setup_link_seconds() -> int:
    """The provider's email link lifetime (Supabase Auth: Email OTP expiration), stated in the email."""
    try:
        value = int(os.environ.get('BRI_SETUP_LINK_SECONDS', '3600'))
    except ValueError:
        value = 3600
    return value if 300 <= value <= 86400 else 3600


def _record(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, subject: UUID, stage: str,
            result: str, reference: UUID | None, correlation: UUID) -> UUID:
    uid, sid, issuer, totp = _session_args(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT bri.record_customer_admin_onboarding(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                               (customer, uid, sid, issuer, totp, subject, stage, result, reference, correlation)).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer onboarding record unavailable') from exc
    if row is None or row[0] is None:
        raise DatabaseUnavailable('customer onboarding record unavailable')
    return UUID(str(row[0]))


def issue_onboarding(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, subject: UUID,
                     request_id: UUID, transport: httpx.BaseTransport | None = None) -> dict:
    """Everything the website server needs to send the two onboarding emails to one prepared administrator.
    Returned only to the website server (edge token + the platform administrator's session), never stored."""
    admin = provider_admin(supabase_url, transport)
    if not invitations_enabled():
        raise OnboardingUnavailable
    uid, sid, issuer, totp = _session_args(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT * FROM bri.customer_admin_onboarding_target(%s,%s,%s,%s,%s,%s)',
                               (customer, uid, sid, issuer, totp, subject)).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc  # the account has already set its own password
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer onboarding unavailable') from exc
    if row is None:
        raise CustomerPreparationDenied
    account_id, mailbox, first, last, customer_name = row
    token = admin.setup_link(UUID(str(account_id)), mailbox)  # replaces any earlier link at the provider
    lifetime = setup_link_seconds()
    reference = _record(supabase_url, dsn, identity, customer, subject, 'issued', 'success', None, request_id)
    origin = admin.web_origin
    return {'reference': str(reference), 'principal_id': str(subject), 'email': mailbox,
            'first_name': first or '', 'last_name': last or '', 'customer_name': customer_name,
            'login_url': f'{origin}/login',
            'setup_url': f'{origin}/auth/account-setup?token_hash={token}&type=recovery',
            'expires_at': (datetime.now(UTC) + timedelta(seconds=lifetime)).isoformat(timespec='seconds'),
            'expires_in_hours': round(lifetime / 3600, 1)}


def record_onboarding_outcome(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str,
                              subject: UUID, payload: OnboardingOutcome, request_id: UUID) -> dict:
    if not invitations_enabled():
        raise OnboardingUnavailable
    _record(supabase_url, dsn, identity, customer, subject, 'sent',
            'success' if payload.outcome == 'submitted' else 'failure', payload.reference, request_id)
    return {'principal_id': str(subject), 'outcome': payload.outcome}


def reissue_temporary_password(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str,
                               subject: UUID, transport: httpx.BaseTransport | None = None) -> dict:
    """Only for an account still waiting for its first own password (BRI flag set): never overwrites a
    password the administrator chose."""
    admin = provider_admin(supabase_url, transport)
    account_id, mailbox, change_required, _ = _account_for(supabase_url, dsn, identity, customer, subject)
    if not change_required:
        raise CustomerConflict
    secret = temporary_password()
    admin.set_password(account_id, secret, True)
    return {'principal_id': str(subject), 'email': mailbox, 'setup': 'temporary_password', 'temporary_password': secret}


def _communication(row: tuple | None, iso) -> dict:
    """Mail-server acceptance is reported as 'submitted'; BRI never claims delivery."""
    if row is None:
        return {'status': 'none', 'last_issued_at': None, 'last_sent_at': None, 'submitted_count': 0}
    issued, sent, outcome, count = row
    if issued is None:
        status = 'none'
    elif sent is None or issued > sent:  # the latest link has no sending outcome (yet)
        status = 'issued'
    else:
        status = 'submitted' if outcome == 'success' else 'failed'
    return {'status': status, 'last_issued_at': iso(issued), 'last_sent_at': iso(sent), 'submitted_count': int(count or 0)}


def read_administrator_accounts(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str) -> list[dict]:
    try:
        with _dedicated(supabase_url, dsn) as conn:
            rows = conn.execute('SELECT * FROM bri.read_customer_admin_accounts(%s,%s,%s,%s)',
                                (UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, customer)).fetchall()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer administrators unavailable') from exc
    communications: dict[str, tuple] = {}
    try:
        with _dedicated(supabase_url, dsn) as conn:
            for principal, issued, sent, outcome, count in conn.execute(
                    'SELECT * FROM bri.read_customer_admin_communications(%s,%s,%s,%s)',
                    (UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, customer)).fetchall():
                communications[str(principal)] = (issued, sent, outcome, count)
    except psycopg.errors.UndefinedFunction:
        communications = {}  # 0012 not installed yet: no communication history to show
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer administrators unavailable') from exc
    iso = lambda value: value.isoformat() if isinstance(value, datetime) else None
    out = []
    for (principal, mailbox, first, last, status, eligible, invited, confirmed_email, last_sign_in,
         change_required, prepared) in rows:
        if eligible:
            stage = 'eligible'
        elif status == 'active':
            stage = 'confirmation_expired'
        elif change_required:
            stage = 'password_change_required'
        else:
            stage = 'awaiting_confirmation'
        out.append({'principal_id': str(principal), 'email': mailbox, 'first_name': first, 'last_name': last,
                    'membership_status': status, 'eligible': bool(eligible), 'stage': stage,
                    'invited_at': iso(invited), 'last_sign_in_at': iso(last_sign_in), 'prepared_at': iso(prepared),
                    'onboarding': _communication(communications.get(str(principal)), iso)})
    return out


def set_initial_password(supabase_url: str, identity: AuthenticatedIdentity, payload: InitialPassword,
                         transport: httpx.BaseTransport | None = None) -> None:
    """The account owner replaces a BRI temporary password (or sets the first one after an invitation).
    Allowed only while BRI's flag is set on that very account; clears the flag atomically with the change."""
    admin = provider_admin(supabase_url, transport)
    if not strong_enough(payload.password):
        raise ValueError('password too weak')
    uid = UUID(identity.auth_user_id)
    user = admin.read(uid)
    if ProviderAdmin._id(user) != uid or (user.get('app_metadata') or {}).get(FLAG) is not True:
        raise CustomerConflict
    # Without a TOTP-verified session only an account that has no verified authenticator yet may set its password
    # (from the setup link or the temporary password); an account with an authenticator must verify it first.
    factors = user.get('factors') if isinstance(user.get('factors'), list) else []
    if identity.assurance_level != 'aal2' and any(isinstance(f, dict) and f.get('status') == 'verified' for f in factors):
        raise CustomerPreparationDenied
    admin.set_password(uid, payload.password, False)
