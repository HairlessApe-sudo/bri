"""Server-only customer administration adapter. Never falls back to bri_app."""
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
