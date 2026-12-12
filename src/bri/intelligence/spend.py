"""Durable AI spend control for the governed Gateway.

The maximum authorized cost of a request is reserved atomically in PostgreSQL before any data
leaves BRI (db/ai_changes/0001_ai_gateway_controls.sql) and reconciled once afterwards. The
ledger survives restarts, redeployments and multiple processes; concurrent reservations
serialise on the platform controls row. Provider-side budgets are a supplementary backstop.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Protocol

REFUSALS = {'ai_unavailable', 'ai_disabled', 'ai_mode_mismatch', 'ai_cost_limit', 'ai_daily_budget', 'ai_monthly_budget'}


class SpendRefused(Exception):
    """Reservation refused; nothing was sent. ``str(exc)`` is one of REFUSALS."""


class SpendLedgerUnavailable(RuntimeError):
    """The ledger could not be reached: fail closed, send nothing."""


@dataclass(frozen=True)
class Effective:
    """Effective configuration recorded for restricted audit (never shown to ordinary users)."""
    mode: str
    provider: str
    model: str
    config_version: str


class SpendLedger(Protocol):
    def customer_mode(self, tenant_id: str) -> str: ...
    def reserve(self, tenant_id: str, principal_id: str, effective: Effective, amount: Decimal) -> str: ...
    def settle(self, reservation_id: str, outcome: str, charged: Decimal | None = None,
               tokens: tuple[int, int] | None = None) -> None: ...


class PostgresSpendLedger:
    """Uses the existing restricted application login; each call is its own committed transaction."""

    def __init__(self, connect: Callable):
        self._connect = connect

    def _call(self, sql: str, params: tuple):
        import psycopg
        try:
            with self._connect() as connection:
                row = connection.execute(sql, params).fetchone()
                connection.commit()
                return row
        except psycopg.errors.RaiseException as exc:
            reason = (exc.diag.message_primary or '').strip()
            if reason in REFUSALS:
                raise SpendRefused(reason) from None
            raise SpendLedgerUnavailable('ledger_error') from None
        except Exception:
            raise SpendLedgerUnavailable('ledger_unreachable') from None

    def customer_mode(self, tenant_id: str) -> str:
        mode = self._call('SELECT bri.ai_customer_mode(%s)', (tenant_id,))[0]
        if mode not in ('bri_ai', 'custom_ai', 'disabled', 'unavailable'):
            raise SpendLedgerUnavailable('ledger_error')
        return mode

    def reserve(self, tenant_id, principal_id, effective, amount):
        return str(self._call('SELECT bri.ai_reserve(%s,%s,%s,%s,%s,%s,%s)',
                              (tenant_id, principal_id, effective.mode, effective.provider, effective.model,
                               effective.config_version, amount))[0])

    def settle(self, reservation_id, outcome, charged=None, tokens=None):
        prompt, completion = tokens if tokens else (None, None)
        self._call('SELECT bri.ai_settle(%s,%s,%s,%s,%s)', (reservation_id, outcome, charged, prompt, completion))


class MemorySpendLedger:
    """Test double with the same semantics as the SQL functions (single process only)."""

    def __init__(self, *, enabled=True, modes=None, per_question=Decimal('0.05'), daily=Decimal('2'),
                 monthly=Decimal('20'), tenant_daily=None, tenant_monthly=None):
        self.enabled, self.modes = enabled, dict(modes or {})
        self.per_question, self.daily, self.monthly = per_question, daily, monthly
        self.tenant_daily = tenant_daily if tenant_daily is not None else daily
        self.tenant_monthly = tenant_monthly if tenant_monthly is not None else monthly
        self.rows: dict[str, dict] = {}
        self._lock = threading.Lock()

    def customer_mode(self, tenant_id):
        return 'unavailable' if not self.enabled else self.modes.get(tenant_id, 'disabled')

    def reserve(self, tenant_id, principal_id, effective, amount):
        with self._lock:
            if not self.enabled:
                raise SpendRefused('ai_unavailable')
            mode = self.modes.get(tenant_id, 'disabled')
            if mode == 'disabled':
                raise SpendRefused('ai_disabled')
            if mode != effective.mode:
                raise SpendRefused('ai_mode_mismatch')
            if amount > self.per_question:
                raise SpendRefused('ai_cost_limit')
            now = datetime.now(timezone.utc)
            def total(filter_):
                return sum(((r['charged'] if r['charged'] is not None else r['reserved'])
                            for r in self.rows.values() if filter_(r)), Decimal('0'))
            same_day = lambda r: r['at'].date() == now.date()
            same_month = lambda r: (r['at'].year, r['at'].month) == (now.year, now.month)
            if (total(lambda r: r['tenant'] == tenant_id and same_day(r)) + amount > self.tenant_daily
                    or total(same_day) + amount > self.daily):
                raise SpendRefused('ai_daily_budget')
            if (total(lambda r: r['tenant'] == tenant_id and same_month(r)) + amount > self.tenant_monthly
                    or total(same_month) + amount > self.monthly):
                raise SpendRefused('ai_monthly_budget')
            rid = str(uuid.uuid4())
            self.rows[rid] = {'tenant': tenant_id, 'principal': principal_id, 'effective': effective,
                              'reserved': amount, 'charged': None, 'outcome': 'reserved', 'tokens': None, 'at': now}
            return rid

    def settle(self, reservation_id, outcome, charged=None, tokens=None):
        with self._lock:
            row = self.rows[reservation_id]
            if row['outcome'] != 'reserved':
                raise SpendLedgerUnavailable('ai_reservation_not_open')
            row['outcome'] = outcome
            row['charged'] = {'not_sent': Decimal('0'), 'unknown': row['reserved']}.get(outcome, charged)
            row['tokens'] = tokens
