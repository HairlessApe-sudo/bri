"""Opt-in disposable PostgreSQL qualification of db/ai_changes/0001_ai_gateway_controls.sql.

Builds on the DEMO-09 lifecycle harness (core 0003-0008, provider edges), installs the AI
Gateway controls as bri_migrator and drives them through the real PostgresSpendLedger as bri_app.
Run: PYTHONPATH=.:src:tests python -m tests.demo14_ai_controls_pg   (add BRI_QUALIFY_AM7=1 for PG17)
"""
import threading
from decimal import Decimal

import psycopg

from tests.demo09_customer_lifecycle_pg import ROOT, Cluster, expect_error, replay
from bri.intelligence.spend import Effective, PostgresSpendLedger, SpendRefused

EXTENSION = ROOT / 'db/ai_changes/0001_ai_gateway_controls.sql'
BRI_AI = Effective('bri_ai', 'openai', 'model-x', 'cfg-1')


def qualify():
    checks = []
    with Cluster() as cluster:
        owner, migration, _ = replay(cluster)
        owner.execute("INSERT INTO bri.tenants(tenant_id,display_name,sector) VALUES "
                          "('tenant-a','A','test'),('tenant-b','B','test')")
        expect_error(owner, EXTENSION.read_text(), None, '42501')
        with migration.transaction():
            migration.execute(EXTENSION.read_text(), prepare=False)
        migration.execute((ROOT / 'db/iam_changes/0008_administrator_suspension_recovery_readback.sql').read_text(), prepare=False)
        checks.append('installs as bri_migrator only; customer administration readback unchanged afterwards')

        app, admin = cluster.connect('bri_app'), cluster.connect('bri_customer_admin_api')
        for table in ('ai_platform_controls', 'ai_customer_settings', 'ai_spend'):
            expect_error(app, f'SELECT * FROM bri.{table}', None, '42501')
            expect_error(app, f'DELETE FROM bri.{table}', None, '42501')
        expect_error(admin, "SELECT bri.ai_reserve('tenant-a','p','bri_ai','x','y','z',0.01)", None, '42501')
        checks.append('bri_app has no table access; customer administration login cannot reserve')

        book = PostgresSpendLedger(lambda: cluster.connect('bri_app'))
        assert book.customer_mode('tenant-a') == 'unavailable'
        try:
            book.reserve('tenant-a', 'p', BRI_AI, Decimal('0.01')); raise AssertionError('reserved while disabled')
        except SpendRefused as exc:
            assert str(exc) == 'ai_unavailable'
        checks.append('fresh install: inference disabled platform-wide (fail closed)')

        migration.execute("UPDATE bri.ai_platform_controls SET inference_enabled=true, per_question_eur=0.05, daily_eur=0.10, monthly_eur=0.20")
        assert book.customer_mode('tenant-a') == 'disabled'
        def refused(tenant, amount, effective=BRI_AI):
            try:
                book.reserve(tenant, 'p', effective, Decimal(amount)); return None
            except SpendRefused as exc:
                return str(exc)
        assert refused('tenant-a', '0.01') == 'ai_disabled'
        migration.execute("INSERT INTO bri.ai_customer_settings(tenant_id,mode,daily_eur,monthly_eur) VALUES "
                          "('tenant-a','bri_ai',0.08,0.15),('tenant-b','custom_ai',1,1)")
        assert refused('tenant-b', '0.01') == 'ai_mode_mismatch'
        checks.append('customer modes: none = disabled; Custom AI never accepts a BRI AI reservation')

        assert refused('tenant-a', '0.06') == 'ai_cost_limit'
        first = book.reserve('tenant-a', 'p', BRI_AI, Decimal('0.04'))
        assert refused('tenant-a', '0.05') == 'ai_daily_budget'  # open reservation counts in full
        book.settle(first, 'settled', Decimal('0.003'), (2000, 300))
        second = book.reserve('tenant-a', 'p', BRI_AI, Decimal('0.04'))
        book.settle(second, 'unknown')
        assert refused('tenant-a', '0.04') == 'ai_daily_budget'  # 0.003 + 0.04 (unknown kept) + 0.04 > 0.08
        third = book.reserve('tenant-a', 'p', BRI_AI, Decimal('0.03'))
        book.settle(third, 'not_sent', Decimal('0'))
        checks.append('per-question cap; daily limit counts open and unknown reservations in full; not_sent releases')

        try:
            book.settle(first, 'settled', Decimal('0'), (0, 0)); raise AssertionError('double settlement')
        except Exception as exc:
            assert 'SpendLedgerUnavailable' in type(exc).__name__
        checks.append('each reservation settles exactly once')

        migration.execute("UPDATE bri.ai_customer_settings SET daily_eur=10, monthly_eur=0.09 WHERE tenant_id='tenant-a'")
        assert refused('tenant-a', '0.05') == 'ai_monthly_budget'
        migration.execute("UPDATE bri.ai_customer_settings SET monthly_eur=10 WHERE tenant_id='tenant-a'")
        migration.execute("UPDATE bri.ai_platform_controls SET daily_eur=0.09")
        assert refused('tenant-a', '0.05') == 'ai_daily_budget'  # platform-wide: 0.043 + 0.05 > 0.09
        checks.append('monthly customer limit and platform-wide daily limit enforced')

        migration.execute("UPDATE bri.ai_platform_controls SET daily_eur=10, monthly_eur=10")
        migration.execute("DELETE FROM bri.ai_spend")
        migration.execute("UPDATE bri.ai_customer_settings SET daily_eur=0.12 WHERE tenant_id='tenant-a'")
        outcomes = []
        def worker():
            outcomes.append(refused('tenant-a', '0.05'))
        threads = [threading.Thread(target=worker) for _ in range(10)]
        [t.start() for t in threads]; [t.join() for t in threads]
        assert outcomes.count(None) == 2 and outcomes.count('ai_daily_budget') == 8, outcomes
        total = migration.execute("SELECT sum(reserved_eur) FROM bri.ai_spend").fetchone()[0]
        assert total == Decimal('0.10'), total
        checks.append('10 concurrent requests from separate connections: exactly 2 reserved, never over the limit')

        migration.execute("UPDATE bri.ai_platform_controls SET inference_enabled=false")
        assert refused('tenant-a', '0.01') == 'ai_unavailable' and book.customer_mode('tenant-a') == 'unavailable'
        checks.append('emergency disable takes effect on the next request without redeployment')

        audit = migration.execute("SELECT DISTINCT provider, model, config_version FROM bri.ai_spend").fetchall()
        assert audit == [('openai', 'model-x', 'cfg-1')], audit
        checks.append('restricted audit records provider, model and configuration version per request')
        for line in checks:
            print('PASS', line)
        print(f'AI Gateway controls qualification passed ({len(checks)} checks)')


if __name__ == '__main__':
    qualify()
