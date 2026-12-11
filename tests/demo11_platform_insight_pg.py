"""Opt-in disposable PostgreSQL qualification of db/iam_changes/0009_platform_customer_insight.sql.

Builds on the DEMO-09 lifecycle harness (accepted manifest + 0005–0008), then installs 0009.
Run: BRI_TEST_PG_BIN=/usr/lib/postgresql/16/bin PYTHONPATH=.:src python -m tests.demo11_platform_insight_pg
Binding run (PostgreSQL 17, Owner/Hermes): add BRI_QUALIFY_AM7=1.
Synthetic data only; nothing touches a hosted database.
"""
from uuid import uuid4

import psycopg

from tests.demo09_customer_lifecycle_pg import ISSUER, ROOT, Cluster, expect_error, replay

FOLDER = ROOT / 'db/iam_changes'


def qualify():
    checks = []
    with Cluster() as cluster:
        owner, migration, platform_uid = replay(cluster)
        dedicated, app = cluster.connect('bri_customer_admin_api'), cluster.connect('bri_app')
        owner.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
        actor = owner.execute('SELECT principal_id FROM bri.iam_installation').fetchone()[0]

        def login():
            sid = uuid4()
            owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
            return sid
        now = lambda: owner.execute('SELECT clock_timestamp()').fetchone()[0]
        create = 'SELECT bri.create_platform_customer(%s,%s,%s,%s,%s,%s,%s,%s,%s)'
        sid = login()
        dedicated.execute(create, ('tenant-synth-alpha', 'Synthetic Alpha', 'municipality', 'Gemeente Alpha', platform_uid, sid, ISSUER, now(), uuid4()))
        sid = login()
        dedicated.execute(create, ('tenant-synth-beta', 'Synthetic Beta', 'water-authority', 'Waterschap Beta', platform_uid, sid, ISSUER, now(), uuid4()))
        sid = login()
        users = {}
        for name in ('a1', 'a2'):
            users[name] = uuid4()
            owner.execute("INSERT INTO auth.users VALUES (%s,%s,clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (users[name], f'{name}@example.invalid'))
        dedicated.execute('SELECT bri.prepare_initial_customer_admins(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                          ('tenant-synth-alpha', platform_uid, sid, ISSUER, now(), users['a1'], 'a1@example.invalid', users['a2'], 'a2@example.invalid', uuid4()))
        dedicated.execute('SELECT * FROM bri.confirm_customer_administrator(%s,%s,%s,%s)', (users['a1'], ISSUER, now(), uuid4()))
        # Units below the alpha root (synthetic; written as owner, as the customer's own tooling would).
        root = owner.execute("SELECT node_id FROM bri.org_nodes WHERE tenant_id='tenant-synth-alpha' AND parent_node_id IS NULL").fetchone()[0]
        owner.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id) VALUES "
                      "('tenant-synth-alpha','dept-a','department','Afdeling Synthese',%s),"
                      "('tenant-synth-alpha','team-a','team','Team Proef','dept-a')", (root,))
        # A customer-internal / non-platform audit event that must never be returned.
        owner.execute("INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,event_type,outcome) "
                      "VALUES ('tenant-synth-alpha',%s,'auth.session.started','success')", (actor,))

        # Install 0009 in one transaction, then its readback.
        with migration.transaction():
            migration.execute((FOLDER / '0009_platform_customer_insight.sql').read_text(), prepare=False)
        migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)
        checks.append('0009 installs in one transaction; readback confirms definer attributes, grants and policies')

        profiles = 'SELECT * FROM bri.read_platform_customer_profiles(%s,%s,%s,%s)'
        structure = 'SELECT * FROM bri.read_platform_customer_structure(%s,%s,%s,%s)'
        audit = 'SELECT * FROM bri.read_platform_customer_audit(%s,%s,%s,%s,%s,%s,%s,%s)'

        rows = dedicated.execute(profiles, (platform_uid, sid, ISSUER, None)).fetchall()
        assert [(r[0], r[1], r[3]) for r in rows] == [('tenant-synth-alpha', 'municipality', 2), ('tenant-synth-beta', 'water-authority', 0)], rows
        assert all(r[2] is not None for r in rows)
        checks.append('profiles: stored organisation type, creation date and administrators prepared, per customer')
        assert dedicated.execute(profiles, (platform_uid, sid, ISSUER, 'tenant-synth-beta')).fetchall()[0][0] == 'tenant-synth-beta'
        assert dedicated.execute(profiles, (platform_uid, sid, ISSUER, 'tenant-unknown')).fetchall() == []
        checks.append('profiles: exact-customer filter; unknown customer returns nothing')

        nodes = dedicated.execute(structure, (platform_uid, sid, ISSUER, 'tenant-synth-alpha')).fetchall()
        assert sorted((n[0], n[1], n[3] or '') for n in nodes) == sorted([(root, 'root', ''), ('dept-a', 'department', root), ('team-a', 'team', 'dept-a')]), nodes
        assert nodes[0][3] is None, 'root first'
        checks.append('structure: full unit hierarchy (id, type, name, parent, created) for the requested customer')
        beta = dedicated.execute(structure, (platform_uid, sid, ISSUER, 'tenant-synth-beta')).fetchall()
        assert len(beta) == 1 and beta[0][1] == 'root' and beta[0][2] == 'Waterschap Beta', beta
        checks.append('structure: cross-customer isolation (beta shows only its own root)')
        assert dedicated.execute(structure, (platform_uid, sid, ISSUER, 'tenant-unknown')).fetchall() == []
        owner.execute("INSERT INTO bri.tenants(tenant_id,display_name,sector) VALUES ('tenant-unmanaged','Unmanaged','other')")
        owner.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name) VALUES ('tenant-unmanaged','r','root','Unmanaged')")
        assert dedicated.execute(structure, (platform_uid, sid, ISSUER, 'tenant-unmanaged')).fetchall() == []
        assert dedicated.execute(profiles, (platform_uid, sid, ISSUER, 'tenant-unmanaged')).fetchall() == []
        checks.append('tenants outside platform customer management (no administrator policy) are not readable')

        page = dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', None, None, None, 100)).fetchall()
        kinds = sorted(r[2] for r in page)
        assert kinds == ['platform.client_admin.prepared', 'platform.client_admin.prepared', 'platform.tenant.created', 'tenant.client_admin.confirmed'], kinds
        assert all(len(r) == 6 for r in page)
        checks.append('audit: platform lifecycle events only (auth.* and customer-internal events excluded); identifiers and outcome only')
        assert [r for r in dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-beta', None, None, None, 100)).fetchall()
                if r[2] != 'platform.tenant.created'] == []
        checks.append('audit: cross-customer isolation')
        first = dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', None, None, None, 2)).fetchall()
        assert len(first) == 3  # page_size + 1 signals another page
        rest = dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', first[1][1], first[1][0], None, 2)).fetchall()
        assert [r[0] for r in first[:2] + rest] == [r[0] for r in page], 'keyset pagination is complete and ordered'
        checks.append('audit: keyset pagination returns every event exactly once, newest first')
        only = dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', None, None, 'tenant.client_admin.confirmed', 100)).fetchall()
        assert [r[2] for r in only] == ['tenant.client_admin.confirmed']
        assert dedicated.execute(audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', None, None, 'auth.session.started', 100)).fetchall() == []
        checks.append('audit: event-type filter cannot reach non-platform events')
        for bad in ((None, None, None, 0), (None, None, None, 101), (now(), None, None, 10)):
            expect_error(dedicated, audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', *bad), '22023')
        checks.append('audit: page size 1–100 and complete cursors enforced')

        for sql, args in ((profiles, (platform_uid, sid, ISSUER, None)), (structure, (platform_uid, sid, ISSUER, 'tenant-synth-alpha')),
                          (audit, (platform_uid, sid, ISSUER, 'tenant-synth-alpha', None, None, None, 10))):
            expect_error(app, sql, args, '42501')
            expect_error(dedicated, sql, (users['a1'],) + args[1:], '42501')  # customer administrator, not platform
            expect_error(dedicated, sql, (platform_uid, uuid4()) + args[2:], '42501')  # unknown session
            expect_error(dedicated, sql, (platform_uid, sid, 'https://evil.example/auth/v1') + args[3:], '42501')
        checks.append('all reads denied to bri_app, customer administrators, unknown sessions and foreign issuers')
        expect_error(dedicated, 'SELECT bri.platform_insight_session(%s,%s,%s)', (platform_uid, sid, ISSUER), '42501')
        expect_error(dedicated, 'SELECT count(*) FROM bri.security_audit_events', (), '42501')
        expect_error(dedicated, 'SELECT count(*) FROM bri.org_nodes', (), '42501')
        checks.append('helper and underlying tables are not directly reachable')
        # The policies only open rows while the dedicated login is the session user.
        with app.transaction(force_rollback=True):
            try:
                n = app.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.tenant.created'").fetchone()[0]
            except psycopg.Error:
                n = 0
        assert n == 0, n
        checks.append('bri_app gains no audit visibility from the new policies')

        owner.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s', (sid,))
        expect_error(dedicated, profiles, (platform_uid, sid, ISSUER, None), '42501')
        checks.append('revoked platform session denied')
        sid = login()
        owner.execute("UPDATE bri.platform_superadmins SET status='suspended' WHERE principal_id=%s", (actor,))
        expect_error(dedicated, structure, (platform_uid, sid, ISSUER, 'tenant-synth-alpha'), '42501')
        checks.append('suspended platform administrator denied')
    for line in checks:
        print('PASS', line)
    print(f'0009 platform customer insight qualification passed ({len(checks)} checks)')


if __name__ == '__main__':
    qualify()
