"""Platform customer insight (0009): profile, organisation structure and lifecycle audit.

Server-only and read-only. Uses the dedicated customer-administration login exactly like
the 0005 customer directory, behind its own runtime gate (BRI_PLATFORM_INSIGHT=qualified).
The database decides authorization; this module never widens what it returns.
"""
from datetime import datetime
from uuid import UUID

import psycopg

from bri.api.authentication import AuthenticatedIdentity
from bri.api.customer_administration import ROLE, CustomerPreparationDenied, approved_customer_admin_target
from bri.api.database import DatabaseUnavailable

AUDIT_EVENTS = {
    'platform.tenant.created': ('Customer created', 'platform administrator'),
    'platform.client_admin.prepared': ('Administrator prepared', 'platform administrator'),
    'tenant.client_admin.confirmed': ('Administrator confirmed own access', 'customer administrator'),
    'platform.client.activated': ('Customer activated', 'platform administrator'),
    'platform.client_admin.suspended': ('Administrator suspended by the platform', 'platform administrator'),
    'tenant.client_admin.suspended': ('Administrator suspended by the customer', 'customer administrator'),
    'platform.client_admin.recovery_prepared': ('Replacement administrator prepared', 'platform administrator'),
}
MAX_NODES = 500


class InvalidInsightRequest(ValueError):
    pass


def _connect(supabase_url: str, dsn: str, identity: AuthenticatedIdentity):
    if identity.assurance_level != 'aal2' or 'totp' not in identity.assurance_methods:
        raise CustomerPreparationDenied
    if not approved_customer_admin_target(supabase_url, dsn):
        raise DatabaseUnavailable('platform insight database is not configured')
    conn = psycopg.connect(dsn, connect_timeout=5)
    if conn.execute('SELECT session_user,current_user').fetchone() != (ROLE, ROLE):
        conn.close()
        raise DatabaseUnavailable('unexpected platform insight database role')
    conn.execute("SET statement_timeout = '5s'")
    return conn


def _caller(identity: AuthenticatedIdentity):
    return UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer


def _run(supabase_url, dsn, identity, sql, args):
    try:
        with _connect(supabase_url, dsn, identity) as conn:
            return conn.execute(sql, (*_caller(identity), *args)).fetchall()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.errors.InvalidParameterValue as exc:
        raise InvalidInsightRequest('invalid audit page') from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('platform insight unavailable') from exc


def read_profiles(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str | None) -> dict[str, dict]:
    rows = _run(supabase_url, dsn, identity, 'SELECT * FROM bri.read_platform_customer_profiles(%s,%s,%s,%s)', (customer,))
    if len(rows) > 100:
        raise DatabaseUnavailable('customer profiles exceed supported result size')
    return {t: {'sector': s, 'created_at': c.isoformat(), 'prepared_administrators': p} for t, s, c, p in rows}


def read_structure(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str) -> dict:
    rows = _run(supabase_url, dsn, identity, 'SELECT * FROM bri.read_platform_customer_structure(%s,%s,%s,%s)', (customer,))
    nodes = [{'node_id': n, 'node_type': k, 'display_name': d, 'parent_node_id': p, 'created_at': c.isoformat()}
             for n, k, d, p, c in rows[:MAX_NODES]]
    return {'customer': customer, 'nodes': nodes, 'truncated': len(rows) > MAX_NODES}


def read_audit(supabase_url: str, dsn: str, identity: AuthenticatedIdentity, customer: str, *,
               event_type: str | None, before: str | None, before_id: str | None, limit: int) -> dict:
    if event_type is not None and event_type not in AUDIT_EVENTS:
        raise InvalidInsightRequest('unsupported event type')
    if not 1 <= limit <= 100 or (before is None) != (before_id is None):
        raise InvalidInsightRequest('invalid audit page')
    try:
        cursor = (datetime.fromisoformat(before), UUID(before_id)) if before else (None, None)
    except ValueError as exc:
        raise InvalidInsightRequest('invalid audit cursor') from exc
    if before and cursor[0].tzinfo is None:
        raise InvalidInsightRequest('invalid audit cursor')
    rows = _run(supabase_url, dsn, identity, 'SELECT * FROM bri.read_platform_customer_audit(%s,%s,%s,%s,%s,%s,%s,%s)',
                (customer, *cursor, event_type, limit))
    page = rows[:limit]
    events = []
    for event_id, occurred_at, kind, outcome, actor, subject in page:
        label, role = AUDIT_EVENTS.get(kind, (None, None))
        if label is None:  # never expected: the database filters; fail closed rather than pass anything through
            raise DatabaseUnavailable('unexpected audit event type')
        events.append({'event_id': str(event_id), 'occurred_at': occurred_at.isoformat(), 'event_type': kind,
                       'label': label, 'outcome': outcome, 'actor': {'role': role, 'principal_id': str(actor)},
                       'subject_principal_id': str(subject) if subject else None})
    more = len(rows) > limit
    return {'customer': customer, 'events': events,
            'next': {'before': page[-1][1].isoformat(), 'before_id': str(page[-1][0])} if more and page else None}
