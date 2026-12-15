"""Server-only customer administration adapter. Never falls back to bri_app."""
import unicodedata
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from bri.api.authentication import AuthenticatedIdentity, has_recent_mfa
from bri.api.database import DatabaseUnavailable, is_approved_app_target

ROLE = 'bri_customer_admin_api'


class CustomerPreparationDenied(Exception):
    pass


class InitialAdminTarget(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider_user_id: UUID
    mailbox: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+$')


class InitialAdminPreparation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    first: InitialAdminTarget
    second: InitialAdminTarget


def approved_customer_admin_target(supabase_url: str, dsn: str) -> bool:
    try:
        parsed = urlsplit(dsn)
        credentials, separator, host = parsed.netloc.rpartition('@')
        user = unquote(credentials.partition(':')[0])
        login, dot, project = user.partition('.')
        if (not separator or login != ROLE or (dot and not project)
                or parse_qs(parsed.query, keep_blank_values=True) != {'sslmode': ['verify-full']}):
            return False
        candidate = parsed._replace(netloc='bri_app' + dot + project + '@' + host)
        return is_approved_app_target(supabase_url, candidate.geturl())
    except ValueError:
        return False


def prepare_initial_admins(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                           customer: str, payload: InitialAdminPreparation, request_id: UUID) -> list[UUID]:
    if not has_recent_mfa(identity) or identity.totp_authenticated_at is None:
        raise CustomerPreparationDenied
    if not approved_customer_admin_target(supabase_url, dsn):
        raise DatabaseUnavailable('customer administration database is not configured')
    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            if conn.execute('SELECT session_user,current_user').fetchone() != (ROLE, ROLE):
                raise DatabaseUnavailable('unexpected customer administration database role')
            conn.execute("SET LOCAL statement_timeout = '8s'; SET LOCAL lock_timeout = '5s'")
            row = conn.execute('SELECT bri.prepare_initial_customer_admins(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (customer, UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer,
                 datetime.fromtimestamp(identity.totp_authenticated_at, UTC),
                 payload.first.provider_user_id, payload.first.mailbox,
                 payload.second.provider_user_id, payload.second.mailbox, request_id)).fetchone()
            if row is None:
                raise DatabaseUnavailable('customer preparation returned no receipt')
            return row[0]
    except (psycopg.errors.InsufficientPrivilege, psycopg.errors.UniqueViolation) as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer preparation unavailable') from exc


# --- DEMO-09 customer lifecycle (db/iam_changes/0006_customer_lifecycle.sql) ---
# Separate runtime gate: BRI_CUSTOMER_LIFECYCLE=qualified plus the dedicated DSN.

def platform_freshness() -> int | None:
    """60 minutes only once the database enforces the same window (0011 installed, declared by
    BRI_CUSTOMER_ONBOARDING=qualified); before that the API keeps the 15-minute window of 0006."""
    import os
    return PLATFORM_LIFECYCLE_MFA_SECONDS if os.environ.get('BRI_CUSTOMER_ONBOARDING') == 'qualified' else None


class CustomerConflict(Exception):
    """The operation is valid but the current state does not allow it."""


class CustomerCreation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tenant_id: str = Field(pattern=r'^tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$')
    display_name: str = Field(min_length=2, max_length=120)
    sector: str = Field(min_length=2, max_length=60)
    root_name: str = Field(min_length=2, max_length=120)


def _dedicated(supabase_url: str, dsn: str):
    if not approved_customer_admin_target(supabase_url, dsn):
        raise DatabaseUnavailable('customer administration database is not configured')
    conn = psycopg.connect(dsn, connect_timeout=5)
    if conn.execute('SELECT session_user,current_user').fetchone() != (ROLE, ROLE):
        conn.close()
        raise DatabaseUnavailable('unexpected customer administration database role')
    conn.execute("SET LOCAL statement_timeout = '8s'; SET LOCAL lock_timeout = '5s'")
    return conn


# Release 2: the platform administrator's customer lifecycle operations accept a TOTP verification up to
# 60 minutes old (the database enforces the same in bri.customer_lifecycle_actor, db/iam_changes/0011).
# Customer administrators' own operations and self-confirmation keep the 15-minute default.
PLATFORM_LIFECYCLE_MFA_SECONDS = 3600


def _totp(identity: AuthenticatedIdentity, max_age_seconds: int | None = None) -> datetime:
    recent = has_recent_mfa(identity) if max_age_seconds is None else has_recent_mfa(identity, max_age_seconds)
    if not recent or identity.totp_authenticated_at is None:
        raise CustomerPreparationDenied
    return datetime.fromtimestamp(identity.totp_authenticated_at, UTC)


def create_customer(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                    payload: CustomerCreation, request_id: UUID) -> str:
    totp = _totp(identity, platform_freshness())
    if any(unicodedata.category(ch) in {'Cc', 'Cf', 'Zl', 'Zp'}
           for value in (payload.display_name, payload.sector, payload.root_name) for ch in value):
        raise CustomerPreparationDenied
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT bri.create_platform_customer(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (payload.tenant_id, payload.display_name.strip(), payload.sector.strip(), payload.root_name.strip(),
                 UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, totp, request_id)).fetchone()
            if row is None or row[0] != payload.tenant_id:
                raise DatabaseUnavailable('customer creation returned no receipt')
            return row[0]
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer creation unavailable') from exc


def confirm_administrator(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                          request_id: UUID) -> dict:
    """The target account confirms its own prepared administrator assignment."""
    totp = _totp(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT * FROM bri.confirm_customer_administrator(%s,%s,%s,%s)',
                (UUID(identity.auth_user_id), identity.issuer, totp, request_id)).fetchone()
            if row is None:
                raise DatabaseUnavailable('administrator confirmation returned no receipt')
            return {'tenant_id': row[0], 'first_confirmation': bool(row[2]), 'eligibility': 'persistent'}
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('administrator confirmation unavailable') from exc


def activate_customer(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                      customer: str, request_id: UUID) -> None:
    totp = _totp(identity, platform_freshness())
    try:
        with _dedicated(supabase_url, dsn) as conn:
            conn.execute('SELECT bri.activate_platform_customer(%s,%s,%s,%s,%s,%s)',
                (customer, UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, totp, request_id))
    except psycopg.errors.CheckViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer activation unavailable') from exc


class RecoveryNotRequired(Exception):
    pass


class RecoveryAdministrator(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider_user_id: UUID
    mailbox: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+$')


def suspend_administrator(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                          customer: str, target: UUID, request_id: UUID) -> dict:
    """Immediate suspension of a customer administrator account (0008). Never blocked
    by the administrator minimum; the database invalidates the target's sessions."""
    totp = _totp(identity)
    try:
        with _dedicated(supabase_url, dsn) as conn:
            row = conn.execute('SELECT * FROM bri.suspend_customer_administrator(%s,%s,%s,%s,%s,%s,%s)',
                (customer, target, UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer,
                 totp, request_id)).fetchone()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('administrator suspension unavailable') from exc
    return {'tenant_id': row[0], 'principal_id': str(row[1]), 'status': 'suspended',
            'eligible_administrators': int(row[2]), 'governance_state': row[3]}


def prepare_recovery_administrator(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                                   customer: str, payload: RecoveryAdministrator, request_id: UUID) -> UUID:
    totp = _totp(identity, platform_freshness())
    try:
        with _dedicated(supabase_url, dsn) as conn:
            return conn.execute('SELECT bri.prepare_recovery_customer_administrator(%s,%s,%s,%s,%s,%s,%s,%s)',
                (customer, UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, totp,
                 payload.provider_user_id, payload.mailbox, request_id)).fetchone()[0]
    except psycopg.errors.ObjectNotInPrerequisiteState as exc:
        raise RecoveryNotRequired from exc
    except psycopg.errors.UniqueViolation as exc:
        raise CustomerConflict from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('administrator recovery unavailable') from exc


def governance_state(activated: bool, eligible: int, required: int) -> str:
    if not activated:
        return 'not_activated'
    return 'normal' if eligible >= required else 'degraded' if eligible > 0 else 'recovery_required'
