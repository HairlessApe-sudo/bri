"""Server-only customer directory; separate runtime and SQL qualification gate."""
from uuid import UUID

import psycopg

from bri.api.authentication import AuthenticatedIdentity
from bri.api.customer_administration import ROLE, CustomerPreparationDenied, approved_customer_admin_target
from bri.api.database import DatabaseUnavailable


def read_platform_customers(supabase_url: str, dsn: str, identity: AuthenticatedIdentity,
                            customer: str | None) -> list[dict]:
    if identity.assurance_level != 'aal2' or 'totp' not in identity.assurance_methods:
        raise CustomerPreparationDenied
    if not approved_customer_admin_target(supabase_url, dsn):
        raise DatabaseUnavailable('customer directory database is not configured')
    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            if conn.execute('SELECT session_user,current_user').fetchone() != (ROLE, ROLE):
                raise DatabaseUnavailable('unexpected customer directory database role')
            conn.execute("SET LOCAL statement_timeout = '5s'")
            rows = conn.execute('SELECT * FROM bri.read_platform_customers(%s,%s,%s,%s)',
                (UUID(identity.auth_user_id), UUID(identity.session_id), identity.issuer, customer)).fetchall()
        if len(rows) > 100:
            raise DatabaseUnavailable('customer directory exceeds supported result size')
        return [{'tenant_id': t, 'display_name': n, 'activated': a, 'eligible_administrators': e,
                 'required_administrators': r} for t, n, a, e, r in rows]
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CustomerPreparationDenied from exc
    except psycopg.Error as exc:
        raise DatabaseUnavailable('customer directory unavailable') from exc
