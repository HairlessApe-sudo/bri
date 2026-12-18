"""Opt-in disposable PostgreSQL qualification of db/iam_changes/0006_customer_lifecycle.sql.

Run: BRI_TEST_PG_BIN=/usr/lib/postgresql/17/bin PYTHONPATH=.:src python -m tests.demo09_customer_lifecycle_pg
Private Unix socket, TCP disabled, trust auth inside a throwaway data directory,
torn down on exit. No DSN, network or credential input.

Default mode: the four AM7 supplemental migrations (0044-0047) are not in git, so
only the three names 0002 references are shimmed (am7_prefix_matches, am7_permit,
am7_consumed) and the shims are revoked from PUBLIC.

BINDING mode (BRI_QUALIFY_AM7=1): PostgreSQL 17 from ~/.local/share/bri-tools and the
exact accepted AM7 supplemental artifacts from ~/.local/share/bri-dev-02-am15, every
file checked against architecture/demo04-migration-manifest.json, no shims:
  BRI_QUALIFY_AM7=1 PYTHONPATH=.:src:tests python -m tests.demo09_customer_lifecycle_pg
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[1]
ISSUER = 'https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1'
BINDING = os.environ.get('BRI_QUALIFY_AM7') == '1'
PG17 = Path.home() / '.local/share/bri-tools/postgresql17/root/usr'
# Original AM7 supplemental artifacts (not in git). BRI_AM7_REFERENCE_DIR replays them on the
# default server too (faithful but non-binding); binding = PostgreSQL 17 + these artifacts.
AM7 = Path(os.environ.get('BRI_AM7_REFERENCE_DIR', str(Path.home() / '.local/share/bri-dev-02-am15')))
REAL_AM7 = BINDING or 'BRI_AM7_REFERENCE_DIR' in os.environ
BIN = PG17 / 'lib/postgresql/17/bin' if BINDING else Path(os.environ.get('BRI_TEST_PG_BIN', '/usr/lib/postgresql/16/bin'))


PROVIDER_EDGES = ('; '.join(f'GRANT {r} TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE'
                             for r in ('bri_app', 'bri_migrator', 'bri_customer_admin_api')))


# Hosted Supabase provider objects (DEMO-14 A5, read-only diagnostic 2026-12-14): pg_stat_statements lives in
# schema `extensions`, its two views carry the extension's own `GRANT SELECT ... TO PUBLIC`, and `extensions` is
# usable only by the platform roles. Every login therefore holds a PUBLIC-derived privilege it cannot reach.
SUPABASE_PROVIDER_OBJECTS = ('CREATE SCHEMA extensions; '
                             'GRANT USAGE ON SCHEMA extensions TO postgres, anon, authenticated, service_role; '
                             'CREATE EXTENSION pg_stat_statements SCHEMA extensions')
# The scan the A5 readback ran (no schema-USAGE requirement), used to prove the simulation reproduces hosted.
OLD_SCAN = ("SELECT n.nspname||'.'||c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f') "
            "AND (has_any_column_privilege(%s,c.oid,'SELECT,INSERT,UPDATE,REFERENCES') "
            "OR has_table_privilege(%s,c.oid,'DELETE,TRUNCATE,TRIGGER')) ORDER BY 1")
HOSTED_A5_OBJECTS = ['extensions.pg_stat_statements', 'extensions.pg_stat_statements_info']


def provider_objects(setup):
    available = setup.execute("SELECT count(*) FROM pg_available_extensions WHERE name='pg_stat_statements'").fetchone()
    assert available == (1,), 'pg_stat_statements unavailable: the Supabase provider-object simulation cannot run'
    setup.execute(SUPABASE_PROVIDER_OBJECTS)
    for role in ('bri_customer_admin_api', 'bri_app'):
        assert [r[0] for r in setup.execute(OLD_SCAN, (role, role)).fetchall()] == HOSTED_A5_OBJECTS, role


class Cluster:
    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix='bri-lifecycle-pg-')
        self.data = Path(self.tmp) / 'data'
        self.as_root = os.geteuid() == 0
        if self.as_root:
            os.chmod(self.tmp, 0o700)
            shutil.chown(self.tmp, 'postgres')
        extra = ['-L', str(PG17 / 'share/postgresql/17')] if BINDING else []
        # Hosted model: the bootstrap superuser is supabase_admin, so a membership granted by the
        # platform appears with grantor supabase_admin, exactly like the hosted provider edge.
        self._run('initdb', '-D', str(self.data), *extra, '--no-locale', '-E', 'UTF8', '-U', 'supabase_admin', '-A', 'trust')
        self._run('pg_ctl', '-D', str(self.data), '-l', f'{self.tmp}/log', '-o', f"-k {self.tmp} -c listen_addresses=''", '-w', 'start')
        with psycopg.connect(host=self.tmp, dbname='postgres', user='supabase_admin', autocommit=True) as bootstrap:
            bootstrap.execute('CREATE ROLE postgres SUPERUSER LOGIN')
        return self

    def _run(self, name, *args):
        command = [str(BIN / name), *args]
        if self.as_root:
            command = ['runuser', '-u', 'postgres', '--', *command]
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=60,
                       env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C',
                            **({'LD_LIBRARY_PATH': str(PG17 / 'lib/x86_64-linux-gnu')} if BINDING else {})})

    def connect(self, role):
        return psycopg.connect(host=self.tmp, dbname='postgres', user=role, autocommit=True)

    def __exit__(self, *exc):
        try:
            self._run('pg_ctl', '-D', str(self.data), '-m', 'immediate', '-w', 'stop')
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)


def replay(cluster):
    setup = cluster.connect('postgres')
    setup.execute('CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; '
                  'CREATE ROLE service_role NOLOGIN; CREATE ROLE bri_app LOGIN NOINHERIT; CREATE ROLE bri_migrator LOGIN NOINHERIT; '
                  'CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT; CREATE SCHEMA bri AUTHORIZATION bri_migrator; '
                  'CREATE SCHEMA auth AUTHORIZATION supabase_admin; GRANT USAGE ON SCHEMA bri TO bri_app')
    # Provider-managed creator edges as on hosted Supabase (ADMIN only, no INHERIT/SET, grantor supabase_admin).
    setup.execute(PROVIDER_EDGES)
    provider_objects(setup)
    setup.execute('CREATE TABLE auth.users(id uuid PRIMARY KEY,email text,email_confirmed_at timestamptz,raw_app_meta_data jsonb,'
                  'is_anonymous boolean,deleted_at timestamptz,banned_until timestamptz,invited_at timestamptz,last_sign_in_at timestamptz,'
                  'raw_user_meta_data jsonb); REVOKE ALL ON SCHEMA auth FROM PUBLIC; '
                  'REVOKE ALL ON TABLE auth.users FROM PUBLIC')
    migration = cluster.connect('bri_migrator')
    manifest = json.loads((ROOT / 'architecture/demo04-migration-manifest.json').read_text())
    prefix = manifest['baseline']
    if REAL_AM7:
        if BINDING:
            assert migration.execute("SELECT current_setting('server_version_num')::int / 10000").fetchone() == (17,)
        for row in prefix:  # identical to Hermes's accepted PG17 AM7 replay (tests/demo09_iam_pg17.py)
            sql = ((AM7 if row.get('source') == 'supplemental-reference' else ROOT) / row['path']).read_bytes()
            assert hashlib.sha256(sql).hexdigest() == row['sha256'], row['path']
            with migration.transaction():
                migration.execute(sql.decode(), prepare=False)
                if row['version'][:4] >= '0003':
                    for prior in prefix[:2]:
                        migration.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s AND checksum IS NULL', (prior['sha256'], prior['version']))
                    migration.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)', (row['version'], row['sha256']))
        assert migration.execute('SELECT bri.am7_prefix_matches(true)').fetchone() == (True,)
        if BINDING:
            print('PASS binding prefix: PostgreSQL 17 + exact AM7 supplemental artifacts (%d files)' % len(prefix))
        else:
            print('NOTE non-binding: original AM7 artifacts on PostgreSQL %s' %
                  migration.execute("SELECT current_setting('server_version')").fetchone()[0])
    for row in ([] if REAL_AM7 else prefix):
        if row.get('source') == 'supplemental-reference':
            continue
        sql = (ROOT / row['path']).read_bytes()
        assert hashlib.sha256(sql).hexdigest() == row['sha256'], row['path']
        with migration.transaction():
            migration.execute(sql.decode(), prepare=False)
    if not REAL_AM7:
        migration.execute("CREATE FUNCTION bri.am7_prefix_matches(boolean) RETURNS boolean LANGUAGE sql AS 'SELECT true'; "
                      "CREATE TABLE bri.am7_permit(id int); CREATE TABLE bri.am7_consumed(operation text); "
                      "REVOKE ALL ON FUNCTION bri.am7_prefix_matches(boolean) FROM PUBLIC; "
                      "REVOKE ALL ON bri.am7_permit, bri.am7_consumed FROM PUBLIC")
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
    from scripts.demo07.bootstrap import package
    from scripts.demo08.customer_iam_install import artifacts, install, manifest as iam_manifest
    assert iam_manifest(artifacts())['sha256'] == '255eaff15b37f2fa5cf55900eeb15d5132b0fd71952af9bd7eb2a179a4844f7a'
    owner = cluster.connect('postgres')
    folder = ROOT / 'db/iam_changes'
    owner.execute((folder / '0001_owner_identity_reader.sql').read_text(), prepare=False)
    with migration.transaction():
        migration.execute("SELECT set_config('bri.iam_package_digest',%s,true)", (package()['sha256'],))
        migration.execute((folder / '0002_platform_bootstrap.sql').read_text(), prepare=False)
    platform_uid = uuid4()
    owner.execute("INSERT INTO auth.users VALUES (%s,'platform@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (platform_uid,))
    installation = owner.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
    owner.execute("SELECT bri.bootstrap_platform_admin(%s,%s,'development',%s,'platform@example.invalid')",
                  (installation, package()['project'], platform_uid))
    install(owner, migration, artifacts())
    migration.execute((folder / '0005_customer_directory.sql').read_text(), prepare=False)
    with migration.transaction():
        migration.execute((folder / '0006_customer_lifecycle.sql').read_text(), prepare=False)
    migration.execute((folder / '0006_customer_lifecycle_readback.sql').read_text(), prepare=False)
    with migration.transaction():
        migration.execute((folder / '0007_administrator_governance.sql').read_text(), prepare=False)
    migration.execute((folder / '0006_customer_lifecycle_readback.sql').read_text(), prepare=False)
    with migration.transaction():
        migration.execute((folder / '0008_administrator_suspension_recovery.sql').read_text(), prepare=False)
    migration.execute((folder / '0008_administrator_suspension_recovery_readback.sql').read_text(), prepare=False)
    return owner, migration, platform_uid


def expect_error(connection, sql, params, code):
    try:
        connection.execute(sql, params)
    except psycopg.Error as exc:
        assert exc.sqlstate == code, (exc.sqlstate, str(exc), sql)
        return
    raise AssertionError(f'expected {code}: {sql}')


def provider_public_objects(owner, migration, dedicated, app):
    """Supabase PUBLIC grants on unreachable provider objects pass; every BRI-relevant variant still fails."""
    readback = (ROOT / 'db/iam_changes/0008_administrator_suspension_recovery_readback.sql').read_text()
    # Same two objects as the hosted diagnostic, and every readback in the replay ran with them present.
    assert [r[0] for r in owner.execute(OLD_SCAN, ('bri_customer_admin_api',) * 2).fetchall()] == HOSTED_A5_OBJECTS
    migration.execute(readback, prepare=False)
    # The PUBLIC grant gives no access: neither login can read the provider views.
    for login in (dedicated, app):
        for rel in HOSTED_A5_OBJECTS:
            expect_error(login, f'SELECT 1 FROM {rel} LIMIT 1', None, '42501')
    variants = {
        'schema usage for PUBLIC': 'GRANT USAGE ON SCHEMA extensions TO PUBLIC',
        'schema usage for the login': 'GRANT USAGE ON SCHEMA extensions TO bri_customer_admin_api',
        'direct grant on a provider view': 'GRANT SELECT ON extensions.pg_stat_statements TO bri_customer_admin_api',
        'column grant on a provider view': 'GRANT SELECT (queryid) ON extensions.pg_stat_statements TO bri_customer_admin_api',
        'non-extension relation granted to PUBLIC': 'CREATE TABLE extensions.probe(x int); GRANT SELECT ON extensions.probe TO PUBLIC',
        'extension-member relation in a BRI schema': 'CREATE VIEW bri.probe AS SELECT 1 AS x; '
            'ALTER EXTENSION pg_stat_statements ADD VIEW bri.probe; GRANT SELECT ON bri.probe TO PUBLIC',
        'BRI table granted to PUBLIC': 'GRANT SELECT ON bri.tenants TO PUBLIC',
        'BRI table granted to the login': 'GRANT SELECT ON bri.tenants TO bri_customer_admin_api',
    }
    for label, variant in variants.items():
        owner.execute('BEGIN')
        try:
            owner.execute(variant)
            try:
                owner.execute(readback, prepare=False)
                raise AssertionError(f'readback accepted: {label}')
            except psycopg.errors.RaiseException:
                pass
        finally:
            owner.execute('ROLLBACK')
    return ['Supabase provider objects simulated (extensions.pg_stat_statements[_info], PUBLIC SELECT, no schema usage): '
            'old scan flags exactly the hosted A5 objects; corrected readbacks pass',
            'provider views unreadable by bri_customer_admin_api and bri_app (permission denied)',
            f'corrected readback still rejects {len(variants)} BRI-relevant variants: ' + '; '.join(variants)]


def a5_continuation():
    """Hosted A5 replayed on a fresh cluster: the A5 readback fails after 0003 committed; the installer then
    continues from exactly that state (0003 verified, never re-run) with the corrected 0004 readback."""
    import scripts.demo08.customer_iam_install as iam
    from scripts.demo13 import customer_admin_install as inst
    original, outcome = iam.install, []
    nl = '\n'

    def hosted_then_continue(owner, migrator, files):
        with owner.transaction():
            owner.execute(files[iam.FILES[0]].decode(), prepare=False)                     # A5: 0003 committed
        a5_readback = files[iam.FILES[2]].decode().replace(nl + '        AND ' + inst.PROVIDER_PUBLIC_EXEMPTION, '')
        a5_readback = a5_readback.replace(nl + '       AND ' + inst.PROVIDER_PUBLIC_EXEMPTION, '')
        assert inst.PROVIDER_PUBLIC_EXEMPTION not in a5_readback
        try:
            with migrator.transaction():
                migrator.execute(files[iam.FILES[1]].decode(), prepare=False)
                migrator.execute(a5_readback, prepare=False)
            raise AssertionError('A5 readback accepted the provider objects')
        except psycopg.errors.RaiseException as exc:
            assert 'Customer administration effective ACL verification failed' in str(exc), exc
        assert inst.state(owner) == {'0003': True, '0004': False, '0005': False, '0006': False, '0008': False, '0009': False,
                                     '0010': False, '0011': False, '0012': False, '0013': False, '0014': False}
        inst.reader_matches_0003(owner)
        assert inst.login_relation_exposure(owner) == []
        assert inst.login_function_exposure(owner) == []
        owner.execute('BEGIN')  # the forecast catches a hosted-only bri function the 0004 readback would reject
        try:
            owner.execute("CREATE FUNCTION bri.hosted_drift() RETURNS int LANGUAGE sql AS 'SELECT 1'")
            assert inst.login_function_exposure(owner) == ['bri.hosted_drift()']
        finally:
            owner.execute('ROLLBACK')
        before = owner.execute('SELECT count(*) FROM bri.schema_migrations').fetchone()
        inst.install_0004(migrator)                                                          # continuation
        assert owner.execute('SELECT count(*) FROM bri.schema_migrations').fetchone() == before
        outcome.append(True)

    iam.install = hosted_then_continue
    try:
        with Cluster() as cluster:
            replay(cluster)
    finally:
        iam.install = original
    assert outcome == [True]
    return ['A5 reproduced: original 0004 readback fails on the simulated provider objects after 0003 committed',
            'preflight forecast: no relation or function exposure (hosted-only executable bri function detected)',
            'continuation from "0003 committed": accepted reader verified (not re-run), no login exposure, corrected 0004 '
            'readback and full core 0005-0008 commit; migration ledger unchanged by IAM']


def qualify():
    with Cluster() as cluster:
        owner, migration, platform_uid = replay(cluster)
        dedicated, app = cluster.connect('bri_customer_admin_api'), cluster.connect('bri_app')
        from scripts.demo13.customer_admin_install import runtime_prerequisites
        # Hosted Release 1 finding: no migration pins the Auth issuer. The preflight must report it.
        assert runtime_prerequisites(owner) == ['Auth issuer pinned in bri.provider_event_source'], runtime_prerequisites(owner)
        owner.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
        assert runtime_prerequisites(owner) == []
        actor = owner.execute('SELECT principal_id FROM bri.iam_installation').fetchone()[0]
        sid = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
        now = owner.execute('SELECT clock_timestamp()').fetchone()[0]
        create = 'SELECT bri.create_platform_customer(%s,%s,%s,%s,%s,%s,%s,%s,%s)'
        args = lambda t, totp=now, s=sid: (t, 'Black Raven Studios', 'internal', 'Black Raven Studios', platform_uid, s, ISSUER, totp, uuid4())
        checks = []

        # Create: only the dedicated login, fresh TOTP, live session, valid identifier.
        expect_error(app, create, args('tenant-brs'), '42501'); checks.append('bri_app cannot create')
        expect_error(dedicated, create, args('tenant-brs', totp=now.replace(year=now.year - 1)), '42501'); checks.append('stale TOTP denied')
        expect_error(dedicated, create, args('tenant-brs', s=uuid4()), '42501'); checks.append('unknown session denied')
        expect_error(dedicated, create, args('Tenant-Bad'), '42501'); checks.append('invalid identifier denied')
        migration.execute("CREATE FUNCTION bri.later_definer() RETURNS int LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'")
        assert dedicated.execute("SELECT has_function_privilege('bri.later_definer()','EXECUTE')").fetchone() == (False,)
        assert app.execute("SELECT has_function_privilege('bri.later_definer()','EXECUTE')").fetchone() == (False,)
        migration.execute('DROP FUNCTION bri.later_definer()')
        checks.append('later bri_migrator functions are not executable by default (explicit grants only)')
        checks.append('runtime prerequisites: missing Auth issuer pin reported by preflight; complete after pinning')
        for spoof in ('Black\u061cRaven', 'Black\U000e0041Raven'):
            expect_error(dedicated, create, ('tenant-spoof', spoof, 'internal', 'Root', platform_uid, sid, ISSUER, now, uuid4()), '42501')
        bidi = ('tenant-spoof', 'Black\u202eRaven', 'internal', 'Root', platform_uid, sid, ISSUER, now, uuid4())
        expect_error(dedicated, create, bidi, '42501'); checks.append('bidi/zero-width characters in names rejected')
        assert dedicated.execute(create, args('tenant-brs')).fetchone() == ('tenant-brs',)
        # Existing security lifecycle: the actor's new root authority invalidates their sessions.
        assert owner.execute('SELECT revoked_at IS NOT NULL FROM bri.auth_sessions WHERE session_id=%s', (sid,)).fetchone() == (True,)
        expect_error(dedicated, create, args('tenant-brs-2'), '42501'); checks.append('creating a customer ends the creator session (re-authentication required)')
        def relogin():
            new = uuid4()
            owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, new))
            return new
        sid = relogin()
        expect_error(dedicated, create, args('tenant-brs', s=sid), '23505'); checks.append('duplicate customer rejected')
        perms = owner.execute("SELECT array_agg(r.permission) FROM bri.auth_role_assignments a JOIN bri.role_permissions r USING(tenant_id,role_id) "
                              "WHERE a.tenant_id='tenant-brs' AND a.principal_id=%s", (actor,)).fetchone()[0]
        assert perms == ['platform:client_admin:manage'], perms; checks.append('platform authority is client-admin only (no knowledge permission)')
        assert owner.execute("SELECT count(*) FROM bri.org_nodes WHERE tenant_id='tenant-brs' AND parent_node_id IS NULL").fetchone() == (1,)
        assert owner.execute("SELECT min_emergency_admins FROM bri.tenant_admin_policies WHERE tenant_id='tenant-brs'").fetchone() == (2,)
        assert owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-brs' AND event_type='platform.tenant.created'").fetchone() == (1,)
        directory = dedicated.execute('SELECT * FROM bri.read_platform_customers(%s,%s,%s,%s)', (platform_uid, sid, ISSUER, 'tenant-brs')).fetchall()
        assert directory == [('tenant-brs', 'Black Raven Studios', False, 0, 2)], directory; checks.append('directory shows new customer, not activated, 0/2')

        # Prepare two administrator accounts with the accepted routine.
        first, second, stranger = uuid4(), uuid4(), uuid4()
        for uid, mail in ((first, 'a1@example.invalid'), (second, 'a2@example.invalid'), (stranger, 'x@example.invalid')):
            owner.execute("INSERT INTO auth.users VALUES (%s,%s,clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (uid, mail))
        principals = dedicated.execute('SELECT bri.prepare_initial_customer_admins(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                                       ('tenant-brs', platform_uid, sid, ISSUER, now, first, 'a1@example.invalid', second, 'a2@example.invalid', uuid4())).fetchone()[0]
        assert len(principals) == 2

        activate = 'SELECT bri.activate_platform_customer(%s,%s,%s,%s,%s,%s)'
        expect_error(dedicated, activate, ('tenant-brs', platform_uid, sid, ISSUER, now, uuid4()), '23514'); checks.append('activation blocked below two eligible administrators')

        confirm = 'SELECT * FROM bri.confirm_customer_administrator(%s,%s,%s,%s)'
        fresh = lambda: owner.execute('SELECT clock_timestamp()').fetchone()[0]
        expect_error(app, confirm, (first, ISSUER, fresh(), uuid4()), '42501'); checks.append('bri_app cannot confirm')
        expect_error(dedicated, confirm, (stranger, ISSUER, fresh(), uuid4()), '42501'); checks.append('unprepared account cannot self-confirm')
        expect_error(dedicated, confirm, (platform_uid, ISSUER, fresh(), uuid4()), '42501'); checks.append('platform administrator cannot confirm as customer administrator')
        expect_error(dedicated, confirm, (first, ISSUER, now.replace(year=now.year - 1), uuid4()), '42501'); checks.append('stale target TOTP denied')
        expect_error(dedicated, confirm, (first, 'https://evil.example/auth/v1', fresh(), uuid4()), '42501'); checks.append('unknown issuer denied')
        first_totp = fresh()
        row = dedicated.execute(confirm, (first, ISSUER, first_totp, uuid4())).fetchone()
        assert row[0] == 'tenant-brs' and row[2] is True, row
        observed = owner.execute("SELECT observed_at FROM bri.client_totp_observations o JOIN bri.auth_identity_links i USING(principal_id) WHERE i.auth_user_id=%s", (first,)).fetchone()[0]
        assert observed == first_totp, (observed, first_totp); checks.append('eligibility evidence is stamped with the provider TOTP time')
        expect_error(dedicated, confirm, (first, ISSUER, first_totp, uuid4()), '42501'); checks.append('a TOTP from before the session cutoff cannot renew eligibility')
        again = dedicated.execute(confirm, (first, ISSUER, fresh(), uuid4())).fetchone()
        assert again[2] is False; checks.append('re-confirmation refreshes eligibility without a second confirmation event')
        expect_error(dedicated, activate, ('tenant-brs', platform_uid, sid, ISSUER, now, uuid4()), '23514'); checks.append('one eligible administrator is not enough')
        second_totp = fresh()
        dedicated.execute(confirm, (second, ISSUER, second_totp, uuid4()))
        assert owner.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-brs'").fetchone() == (2,)
        attributed = owner.execute("SELECT count(*) FROM bri.security_audit_events e JOIN bri.auth_identity_links i ON i.principal_id=e.actor_principal_id "
                                   "WHERE e.event_type='auth.access.changed' AND e.tenant_id='tenant-brs' AND i.auth_user_id=%s", (second,)).fetchone()[0]
        assert attributed >= 1, attributed; checks.append('session-invalidation audit is attributed to the confirming account, not session GUCs')
        # Owner decision: eligibility persists after authentication freshness lapses.
        age = lambda interval: owner.execute("UPDATE bri.client_totp_observations SET (observed_at, verified_until) = "
                      "(SELECT x, x + interval '15 minutes' FROM (SELECT clock_timestamp() - %s::interval AS x) s) WHERE tenant_id='tenant-brs'", (interval,))
        age('3 hours')
        assert owner.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-brs'").fetchone() == (2,)
        checks.append('eligibility persists after authentication freshness lapses (evidence 3 h old)')

        # A provider negative after the TOTP supersedes the observation (then restore).
        principal_second = owner.execute('SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s', (second,)).fetchone()[0]
        owner.execute('SELECT bri.record_client_totp_observation(%s,%s,%s,%s,clock_timestamp(),NULL)', ('tenant-brs', principal_second, second, ISSUER))
        assert owner.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-brs'").fetchone() == (1,)
        checks.append('a later provider negative removes eligibility')
        dedicated.execute(confirm, (second, ISSUER, fresh(), uuid4()))
        assert owner.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-brs'").fetchone() == (2,)

        # A second customer: its platform authority does not cover tenant-brs and vice versa.
        assert dedicated.execute(create, ('tenant-noordlicht-demo', 'Noordlicht', 'municipality', 'Gemeente Noordlicht', platform_uid, sid, ISSUER, now, uuid4())).fetchone()
        sid = relogin()
        expect_error(dedicated, activate, ('tenant-noordlicht-demo', platform_uid, sid, ISSUER, now, uuid4()), '23514'); checks.append('other customer not activatable without its own administrators')

        expect_error(app, activate, ('tenant-brs', platform_uid, sid, ISSUER, now, uuid4()), '42501'); checks.append('bri_app cannot activate')
        expect_error(dedicated, activate, ('tenant-brs', platform_uid, sid, ISSUER, now.replace(year=now.year - 1), uuid4()), '42501'); checks.append('activation requires fresh platform TOTP')
        dedicated.execute(activate, ('tenant-brs', platform_uid, sid, ISSUER, now, uuid4()))
        assert owner.execute("SELECT activated_by FROM bri.client_activation WHERE tenant_id='tenant-brs'").fetchone() == (actor,)
        expect_error(dedicated, activate, ('tenant-brs', platform_uid, sid, ISSUER, now, uuid4()), '42501'); checks.append('activation is one-way')
        assert dedicated.execute('SELECT activated, eligible_administrators FROM bri.read_platform_customers(%s,%s,%s,%s)', (platform_uid, sid, ISSUER, 'tenant-brs')).fetchone() == (True, 2)
        checks.append('activation succeeded with administrator evidence hours old (no simultaneous sign-in)')
        age('30 days')
        with owner.transaction():
            owner.execute("SELECT set_config('bri.tenant_id','tenant-brs',true), set_config('bri.auth_user_id',%s,true)", (str(first),))
            assert owner.execute("SELECT bri.client_is_operational('tenant-brs')").fetchone() == (True,)
        checks.append('customer stays operational with month-old administrator evidence')

        eligible = lambda: owner.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-brs'").fetchone()[0]
        principal_of = lambda uid: owner.execute('SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s', (uid,)).fetchone()[0]
        # Credential change after the evidence (password reset / factor change event) removes eligibility.
        with owner.transaction(force_rollback=True):
            owner.execute('UPDATE bri.session_guards SET latest_provider_change=clock_timestamp() WHERE principal_id=%s', (principal_of(first),))
            assert eligible() == 1
        # An unconfirmed credential operation removes eligibility.
        with owner.transaction(force_rollback=True):
            owner.execute('INSERT INTO bri.credential_operations(operation_id,principal_id,auth_user_id,auth_issuer,kind) '
                          "VALUES (%s,%s,%s,%s,'password_reset')", (uuid4(), principal_of(first), first, ISSUER))
            assert eligible() == 1
        assert eligible() == 2
        checks.append('credential change after evidence, or pending credential operation, removes eligibility')
        # Committed credential change, then the administrator confirms again with a newer TOTP.
        owner.execute('UPDATE bri.session_guards SET latest_provider_change=clock_timestamp() WHERE principal_id=%s', (principal_of(first),))
        assert eligible() == 1
        expect_error(dedicated, confirm, (first, ISSUER, owner.execute("SELECT clock_timestamp()-interval '1 second'").fetchone()[0], uuid4()), '42501')
        dedicated.execute(confirm, (first, ISSUER, fresh(), uuid4()))
        assert eligible() == 2
        checks.append('after a credential change only a newer TOTP re-confirmation restores eligibility')
        with migration.transaction():
            migration.execute((ROOT / 'db/iam_changes/0007_administrator_governance.sql').read_text(), prepare=False)
        checks.append('0007 re-run is a no-op')

        # Four-eyes approval freshness: 4 hours (0010 approval_actor patched by 0007).
        principal_first = owner.execute('SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s', (first,)).fetchone()[0]
        admin_sid = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (first, principal_first, admin_sid))
        def approval_actor(age):
            with owner.transaction():
                owner.execute("SELECT set_config('bri.auth_user_id',%s,true), set_config('bri.session_id',%s,true), "
                              "set_config('bri.auth_issuer',%s,true), set_config('bri.tenant_id','tenant-brs',true), "
                              "set_config('bri.correlation_id',%s,true), set_config('bri.aal','aal2',true), "
                              "set_config('bri.totp_at',(clock_timestamp()-%s::interval)::text,true)",
                              (str(first), str(admin_sid), ISSUER, str(uuid4()), age))
                return owner.execute("SELECT bri.approval_actor('tenant-brs')").fetchone()[0]
        assert approval_actor('3 hours 50 minutes') == principal_first
        try:
            approval_actor('4 hours 10 minutes'); raise AssertionError('stale four-eyes actor accepted')
        except psycopg.Error as exc:
            assert exc.sqlstate == '42501', exc.sqlstate
        checks.append('four-eyes approval actor accepts TOTP within 4 hours, rejects older')
        definition = owner.execute("SELECT pg_get_functiondef('bri.approval_actor(text)'::regprocedure)").fetchone()[0]
        assert "interval '4 hours'" in definition and "15 minutes" not in definition
        events = owner.execute("SELECT event_type, count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-brs' AND event_type NOT LIKE 'auth.%' GROUP BY 1 ORDER BY 1").fetchall()
        assert events == [('platform.client.activated', 1), ('platform.client_admin.prepared', 2), ('platform.tenant.created', 1), ('tenant.client_admin.confirmed', 2)], events
        checks.append('audit trail: created, 2 prepared, 2 confirmed, activated')

        checks += suspension_and_recovery(owner, migration, dedicated, app, platform_uid, actor, sid, first, second, admin_sid, fresh, eligible, principal_of)

        # bri_app cannot forge lifecycle audit events.
        expect_error(app, "INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome) VALUES ('tenant-brs',%s,%s,'platform.client.activated','success')", (actor, actor), '42501')
        checks.append('bri_app cannot forge lifecycle audit events')

        # Revocation: a revoked platform session cannot create.
        owner.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s', (sid,))
        expect_error(dedicated, create, args('tenant-after-revoke', s=sid), '42501'); checks.append('revoked platform session denied')
        checks += qualify_api(cluster, owner, platform_uid, actor)
        checks += provider_edge(owner, migration)
        checks += provider_public_objects(owner, migration, dedicated, app)
        checks += a5_continuation()
        if REAL_AM7:
            checks += am7_recognition(migration)
        for line in checks:
            print('PASS', line)
        print(f'Customer lifecycle qualification passed ({len(checks)} checks)')


def suspension_and_recovery(owner, migration, dedicated, app, platform_uid, actor, sid, first, second, first_sid, fresh, eligible, principal_of):
    """Owner decision (10 Dec, afternoon): suspension never blocked by the count; degraded/recovery states."""
    checks = []
    suspend = 'SELECT * FROM bri.suspend_customer_administrator(%s,%s,%s,%s,%s,%s,%s)'
    recover = 'SELECT bri.prepare_recovery_customer_administrator(%s,%s,%s,%s,%s,%s,%s,%s)'
    def session(uid):
        new = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (uid, principal_of(uid), new))
        return new
    def operational(uid):
        with owner.transaction():
            owner.execute("SELECT set_config('bri.tenant_id','tenant-brs',true), set_config('bri.auth_user_id',%s,true)", (str(uid),))
            return owner.execute("SELECT bri.client_is_operational('tenant-brs')").fetchone()[0]
    def eligible_in_context(uid, subject):
        with owner.transaction():
            owner.execute("SELECT set_config('bri.tenant_id','tenant-brs',true), set_config('bri.auth_user_id',%s,true)", (str(uid),))
            return owner.execute("SELECT bri.eligible_client_admin('tenant-brs',%s)", (subject,)).fetchone()[0]
    p_first, p_second = principal_of(first), principal_of(second)
    second_sid = session(second)
    assert eligible() == 2

    expect_error(app, suspend, ('tenant-brs', p_first, second, second_sid, ISSUER, fresh(), uuid4()), '42501')
    checks.append('bri_app cannot suspend administrators')
    expect_error(dedicated, suspend, ('tenant-brs', p_first, second, second_sid, ISSUER, fresh().replace(year=2000), uuid4()), '42501')
    checks.append('suspension requires a fresh TOTP of the acting administrator')
    expect_error(dedicated, suspend, ('tenant-brs', actor, second, second_sid, ISSUER, fresh(), uuid4()), '42501')
    checks.append('a customer administrator cannot suspend the platform administrator')
    expect_error(dedicated, suspend, ('tenant-noordlicht-demo', p_first, second, second_sid, ISSUER, fresh(), uuid4()), '42501')
    checks.append('no suspension authority outside the own customer')

    # Compromised administrator, at the minimum: suspended immediately by the other administrator.
    row = dedicated.execute(suspend, ('tenant-brs', p_first, second, second_sid, ISSUER, fresh(), uuid4())).fetchone()
    assert row == ('tenant-brs', p_first, 1, 'degraded'), row
    assert owner.execute('SELECT status FROM bri.auth_principals WHERE principal_id=%s', (p_first,)).fetchone() == ('suspended',)
    assert owner.execute('SELECT revoked_at IS NOT NULL FROM bri.auth_sessions WHERE session_id=%s', (first_sid,)).fetchone() == (True,)
    assert owner.execute("SELECT actor_principal_id FROM bri.security_audit_events WHERE event_type='tenant.client_admin.suspended' AND subject_principal_id=%s", (p_first,)).fetchone() == (p_second,)
    checks.append('compromised administrator at the minimum suspended immediately (no Supabase step); sessions revoked; audited')
    assert operational(second) is True
    checks.append('degraded (1 eligible): ordinary customer operations remain available')
    assert eligible_in_context(second, p_first) is False and eligible_in_context(second, p_second) is True
    checks.append('degraded: only one eligible administrator, so four-eyes (two distinct eligible) is blocked')
    expect_error(dedicated, suspend, ('tenant-brs', p_second, first, session(first), ISSUER, fresh(), uuid4()), '42501')
    checks.append('the suspended administrator has no authority left')

    expect_error(owner, 'INSERT INTO bri.platform_superadmins(principal_id,status) VALUES (%s,%s)', (p_second, 'active'), '42501')
    checks.append('a customer administrator account can never receive a platform grant')
    # Recovery by the platform authority: replacement administrator, self-confirmed.
    replacement, extra = uuid4(), uuid4()
    for uid, mail in ((replacement, 'r1@example.invalid'), (extra, 'r2@example.invalid')):
        owner.execute("INSERT INTO auth.users VALUES (%s,%s,clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (uid, mail))
    expect_error(app, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), replacement, 'r1@example.invalid', uuid4()), '42501')
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), platform_uid, 'platform@example.invalid', uuid4()), '42501')
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), first, 'a1@example.invalid', uuid4()), '23505')
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), replacement, 'wrong@example.invalid', uuid4()), '23505')
    expect_error(dedicated, recover, ('tenant-brs', second, second_sid, ISSUER, fresh(), replacement, 'r1@example.invalid', uuid4()), '42501')
    checks.append('recovery: platform authority only; never itself, a linked identity or a mismatched mailbox; customer admins cannot add admins this way')
    pending = dedicated.execute(recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), replacement, 'r1@example.invalid', uuid4())).fetchone()[0]
    # The standing (temporarily ineligible) administrator does not open a further slot.
    owner.execute('UPDATE bri.session_guards SET latest_provider_change=clock_timestamp() WHERE principal_id=%s', (p_second,))
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), extra, 'r2@example.invalid', uuid4()), '55000')
    dedicated.execute('SELECT * FROM bri.confirm_customer_administrator(%s,%s,%s,%s)', (second, ISSUER, fresh(), uuid4()))
    second_sid = session(second)
    checks.append('a temporarily ineligible but standing administrator opens no recovery slot')
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), extra, 'r2@example.invalid', uuid4()), '55000')
    checks.append('recovery only restores the minimum (1 eligible + 1 pending: no further preparation)')
    dedicated.execute('SELECT * FROM bri.confirm_customer_administrator(%s,%s,%s,%s)', (replacement, ISSUER, fresh(), uuid4()))
    assert eligible() == 2
    assert owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.client_admin.recovery_prepared' AND subject_principal_id=%s", (pending,)).fetchone() == (1,)
    perms = owner.execute("SELECT coalesce(array_agg(r.permission),'{}') FROM bri.auth_role_assignments a JOIN bri.role_permissions r USING(tenant_id,role_id) WHERE a.principal_id=%s", (actor,)).fetchone()[0]
    assert set(perms) == {'platform:client_admin:manage'}, perms
    checks.append('replacement confirms with own TOTP: normal governance restored; recovery audited; platform holds no knowledge permission')

    # Platform authority suspends both remaining administrators: zero eligible, recovery required.
    row = dedicated.execute(suspend, ('tenant-brs', p_second, platform_uid, sid, ISSUER, fresh(), uuid4())).fetchone()
    assert row[2:] == (1, 'degraded'), row
    row = dedicated.execute(suspend, ('tenant-brs', pending, platform_uid, sid, ISSUER, fresh(), uuid4())).fetchone()
    assert row[2:] == (0, 'recovery_required'), row
    assert owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.client_admin.suspended' AND tenant_id='tenant-brs'").fetchone() == (2,)
    assert operational(platform_uid) is True
    checks.append('platform suspension never blocked: zero eligible = recovery required; customer stays activated')
    a = dedicated.execute(recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), extra, 'r2@example.invalid', uuid4())).fetchone()[0]
    third = uuid4(); owner.execute("INSERT INTO auth.users VALUES (%s,'r3@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (third,))
    b = dedicated.execute(recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), third, 'r3@example.invalid', uuid4())).fetchone()[0]
    assert a and b
    fourth = uuid4(); owner.execute("INSERT INTO auth.users VALUES (%s,'r4@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (fourth,))
    expect_error(dedicated, recover, ('tenant-brs', platform_uid, sid, ISSUER, fresh(), fourth, 'r4@example.invalid', uuid4()), '55000')
    checks.append('recovery from zero: two replacements prepared, a third refused')

    # Idempotent re-run and readback (also detects re-introduced count gates).
    with migration.transaction():
        migration.execute((ROOT / 'db/iam_changes/0008_administrator_suspension_recovery.sql').read_text(), prepare=False)
    migration.execute((ROOT / 'db/iam_changes/0008_administrator_suspension_recovery_readback.sql').read_text(), prepare=False)
    gated = owner.execute(r"""SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='bri'
        AND p.proname IN ('guard_client_activation','guard_client_minimum_change') AND p.prosrc LIKE '%min_emergency_admins%'""").fetchone()
    assert gated == (2,)
    checks.append('0008 re-run is idempotent; readback: no count gate on ordinary work, activation/minimum guards kept')
    return checks


AM7_BODIES = {
    'bri.am7_noordlicht(jsonb,timestamptz)': 'd6e7e1bc7047183d2fab525fd63ee5f7c7296d3e6ebe1ca0d85316cf059d9667',
    'bri.am7_admin_execute(uuid,jsonb)': '4b32e68791523fa4b88c0efeda78e6f71fe23a66f8763aaf6b7712d968ff066c',
    'bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)': 'c847eff86188caa41fbc999785e8fbdefcb730a081f271e73aa8a3307fd91b91',
}


def am7_recognition(migration):
    """0008 recognises the original AM7 functions only by exact body and restricted EXECUTE."""
    readback = (ROOT / 'db/iam_changes/0008_administrator_suspension_recovery_readback.sql').read_text()
    patch = (ROOT / 'db/iam_changes/0008_governance_gate_patch.sql').read_text()
    for signature, digest in AM7_BODIES.items():
        found = migration.execute("SELECT encode(sha256(convert_to(prosrc,'UTF8')),'hex') FROM pg_proc WHERE oid=to_regprocedure(%s)",
                                  (signature,)).fetchone()
        assert found == (digest,), (signature, found)  # unchanged by the 0008 patch
    modified = migration.execute("SELECT pg_get_functiondef(to_regprocedure('bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)'))").fetchone()[0]
    assert "'meets-floor'" in modified
    variants = (modified.replace("'meets-floor'", "'meets-floor' ", 1),
                'GRANT EXECUTE ON FUNCTION bri.am7_admin_execute(uuid,jsonb) TO bri_app',
                'GRANT EXECUTE ON FUNCTION bri.am7_noordlicht(jsonb,timestamptz) TO PUBLIC')
    for variant in variants:
        for sql in (readback, patch):
            migration.execute('BEGIN')
            try:
                migration.execute(variant)
                try:
                    migration.execute(sql, prepare=False)
                    raise AssertionError(f'accepted modified AM7 state: {variant[:60]}')
                except psycopg.errors.RaiseException:
                    pass
            finally:
                migration.execute('ROLLBACK')
    return ['original AM7 Noordlicht functions recognised by exact body hash; bodies unchanged by 0008',
            'changed AM7 body, or EXECUTE granted to bri_app/PUBLIC, is rejected by the 0008 scan and readback']


def provider_edge(owner, migration):
    """The exact provider creator edge is accepted; any other membership still fails every readback."""
    # The 0004 guard and the 0004/0006 readbacks ran during replay with the edge present; their
    # function lists end at their own stage, so only the final (0008) readback is re-run here.
    # All five predicates are byte-identical (tests/test_demo14_provider_edge.py).
    readbacks = [ROOT / 'db/iam_changes/0008_administrator_suspension_recovery_readback.sql']
    edge = owner.execute("SELECT g.rolname, a.admin_option, a.inherit_option, a.set_option FROM pg_auth_members a "
                         "JOIN pg_roles r ON r.oid=a.roleid JOIN pg_roles m ON m.oid=a.member JOIN pg_roles g ON g.oid=a.grantor "
                         "WHERE r.rolname='bri_customer_admin_api'").fetchall()
    assert edge == [('supabase_admin', True, False, False)], edge
    for path in readbacks:
        migration.execute(path.read_text(), prepare=False)
    variants = (
        'GRANT bri_customer_admin_api TO postgres WITH INHERIT TRUE',
        'GRANT bri_customer_admin_api TO postgres WITH SET TRUE',
        'CREATE ROLE edge_probe NOLOGIN; GRANT bri_customer_admin_api TO edge_probe WITH INHERIT FALSE, SET FALSE',
        'CREATE ROLE edge_probe NOLOGIN; GRANT edge_probe TO bri_customer_admin_api WITH INHERIT FALSE, SET FALSE',
    )
    for variant in variants:
        for path in readbacks:
            owner.execute('BEGIN')
            try:
                owner.execute(variant)
                try:
                    owner.execute(path.read_text(), prepare=False)
                    raise AssertionError(f'{path.name} accepted: {variant}')
                except psycopg.errors.RaiseException:
                    pass
            finally:
                owner.execute('ROLLBACK')
    return ['provider creator edge (ADMIN only, grantor supabase_admin) accepted by 0004 install guard and 0004/0006/0008 readbacks',
            f'any other membership on the customer administration login rejected ({len(variants)} variants, final readback)']


def qualify_api(cluster, owner, platform_uid, actor):
    """Drive the real HTTP endpoints against the disposable database."""
    import time
    from unittest.mock import patch
    from bri.api.authentication import AuthenticatedIdentity
    from test_remote_auth_api import make_app
    checks = []
    client, verifier, _ = make_app()
    sid = uuid4()
    owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
    def as_user(uid, session):
        identity = AuthenticatedIdentity(str(uid), str(session), ISSUER, 'aal2', ('password', 'totp'))
        object.__setattr__(identity, 'totp_authenticated_at', int(time.time()))
        verifier.identity = identity
    real_connect = psycopg.connect
    connect = lambda *a, **k: real_connect(host=cluster.tmp, dbname='postgres', user='bri_customer_admin_api')
    url = 'postgresql://bri_customer_admin_api@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full'
    auth = {'Authorization': 'Bearer valid-supabase-token'}
    body = {'tenant_id': 'tenant-api-demo', 'display_name': 'API Demo', 'sector': 'municipality', 'root_name': 'API Demo'}
    with patch.dict(os.environ, {'BRI_CUSTOMER_ADMIN_DATABASE_URL': url}):
        assert client.post('/v1/platform/customers', json=body, headers=auth).status_code == 404
    checks.append('API: lifecycle held (404) until BRI_CUSTOMER_LIFECYCLE=qualified')
    with patch.dict(os.environ, {'BRI_CUSTOMER_LIFECYCLE': 'qualified', 'BRI_CUSTOMER_ADMIN_DATABASE_URL': url}), \
         patch('bri.api.customer_administration.psycopg.connect', side_effect=connect):
        as_user(platform_uid, sid)
        assert client.post('/v1/platform/customers', json={**body, 'actor': 'x'}, headers=auth).status_code == 422
        r = client.post('/v1/platform/customers', json=body, headers=auth)
        assert r.status_code == 201 and r.json() == {'tenant_id': 'tenant-api-demo', 'status': 'created', 'reauthentication_required': True}, r.text
        assert r.headers['cache-control'] == 'no-store'
        assert client.post('/v1/platform/customers', json=body, headers=auth).status_code == 403
        sid = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
        as_user(platform_uid, sid)
        assert client.post('/v1/platform/customers', json=body, headers=auth).status_code == 409
        checks.append('API: create 201, unknown field 422, ended session 403, duplicate 409')
        first, second = uuid4(), uuid4()
        for uid, mail in ((first, 'api1@example.invalid'), (second, 'api2@example.invalid')):
            owner.execute("INSERT INTO auth.users VALUES (%s,%s,clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (uid, mail))
        prep = client.post('/v1/platform/customers/tenant-api-demo/initial-administrators', headers=auth,
                           json={'first': {'provider_user_id': str(first), 'mailbox': 'api1@example.invalid'},
                                 'second': {'provider_user_id': str(second), 'mailbox': 'api2@example.invalid'}})
        assert prep.status_code == 201, prep.text
        r = client.post('/v1/platform/customers/tenant-api-demo/activation', headers=auth)
        assert r.status_code == 409, r.text
        checks.append('API: activation 409 before two eligible administrators')
        time.sleep(1.1)  # the targets sign in (TOTP) after they were prepared
        for uid in (first, second):
            as_user(uid, uuid4())
            r = client.post('/v1/customer-administrator/confirmation', headers=auth)
            assert r.status_code == 200 and r.json() == {'tenant_id': 'tenant-api-demo', 'first_confirmation': True, 'eligibility': 'persistent'}, r.text
        as_user(uuid4(), uuid4())
        assert client.post('/v1/customer-administrator/confirmation', headers=auth).status_code == 403
        checks.append('API: prepared targets self-confirm (200); unknown account 403')
        as_user(platform_uid, sid)
        assert client.post('/v1/platform/customers/tenant-api-demo/activation', headers=auth).status_code == 200
        assert client.post('/v1/platform/customers/tenant-api-demo/activation', headers=auth).status_code == 403
        assert client.post('/v1/platform/customers/Tenant-Bad/activation', headers=auth).status_code == 404
        checks.append('API: activation 200 once, then 403; malformed customer 404')
        p_first = owner.execute('SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s', (first,)).fetchone()[0]
        r = client.post(f'/v1/customers/tenant-api-demo/administrators/{p_first}/suspension', headers=auth)
        assert r.status_code == 200, r.text
        assert r.json() == {'tenant_id': 'tenant-api-demo', 'principal_id': str(p_first), 'status': 'suspended',
                            'eligible_administrators': 1, 'governance_state': 'degraded'}, r.json()
        assert client.post('/v1/customers/tenant-api-demo/administrators/not-a-uuid/suspension', headers=auth).status_code == 422
        checks.append('API: platform suspends an administrator at the minimum (200, degraded); malformed id 422')
        third = uuid4()
        owner.execute("INSERT INTO auth.users VALUES (%s,'api3@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (third,))
        rec = {'provider_user_id': str(third), 'mailbox': 'api3@example.invalid'}
        assert client.post('/v1/platform/customers/tenant-api-demo/recovery-administrators', headers=auth, json={**rec, 'role': 'x'}).status_code == 422
        r = client.post('/v1/platform/customers/tenant-api-demo/recovery-administrators', headers=auth, json=rec)
        assert r.status_code == 201 and r.json()['status'] == 'pending', r.text
        fourth = uuid4()
        owner.execute("INSERT INTO auth.users VALUES (%s,'api4@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (fourth,))
        r = client.post('/v1/platform/customers/tenant-api-demo/recovery-administrators', headers=auth,
                        json={'provider_user_id': str(fourth), 'mailbox': 'api4@example.invalid'})
        assert r.status_code == 409, r.text
        as_user(uuid4(), uuid4())
        assert client.post(f'/v1/customers/tenant-api-demo/administrators/{p_first}/suspension', headers=auth).status_code == 403
        as_user(platform_uid, sid)
        checks.append('API: recovery administrator 201 (pending), not required 409, unknown field 422; unknown caller 403')
        identity = AuthenticatedIdentity(str(platform_uid), str(sid), ISSUER, 'aal1', ('password',))
        verifier.identity = identity
        assert client.post('/v1/platform/customers/tenant-api-demo/activation', headers=auth).status_code in (401, 403)
        checks.append('API: aal1 session cannot operate')
    return checks


def ingestion_order():
    """K1 later applies ingestion migrations 0030-0040, which (re)create count gates.
    Without protection the obsolete rule would return; the qualified rollout path
    (scripts/demo05/operations/execution.py) re-applies the 0008 gate patch inside
    each migration transaction, so it can never commit."""
    from scripts.demo05.operations.execution import governance_gate_patch
    folder = ROOT / 'db/iam_changes'
    ingestion = [p for p in sorted((ROOT / 'db/migrations').glob('00[34]*.sql')) if '0030' <= p.name[:4] <= '0040']
    gated_names = ('csv_has_authority', 'xlsx_has_authority', 'xlsx_governance_authorized',
                   'classification_catalogue_manager', 'client_is_operational')
    with Cluster() as cluster:
        owner, migration, _ = replay(cluster)
        for path in ingestion:  # unprotected path: shows the risk
            with migration.transaction():
                migration.execute(path.read_text(), prepare=False)
        try:
            migration.execute((folder / '0008_administrator_suspension_recovery_readback.sql').read_text(), prepare=False)
            raise AssertionError('readback missed re-introduced count gates')
        except psycopg.Error as exc:
            assert 're-run 0008' in str(exc), exc
    with Cluster() as cluster:
        owner, migration, _ = replay(cluster)
        for path in ingestion:  # qualified rollout path: migration + gate patch, one transaction
            with migration.transaction():
                migration.execute(path.read_text(), prepare=False)
                migration.execute(governance_gate_patch(), prepare=False)
        migration.execute((folder / '0008_administrator_suspension_recovery_readback.sql').read_text(), prepare=False)
        patched = owner.execute("""SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='bri' AND p.proname = ANY(%s) AND p.prosrc NOT LIKE '%%min_emergency_admins%%'""",
            (list(gated_names),)).fetchone()
        assert patched == (len(gated_names),), patched
        # A migration introducing an unrecognised count gate cannot commit through the rollout path.
        try:
            with migration.transaction():
                migration.execute("CREATE FUNCTION bri.later_gate(t text) RETURNS boolean LANGUAGE sql AS "
                                  "$$ SELECT (SELECT count(1) FROM bri.governance_eligible g WHERE g.tenant_id=t) >= "
                                  "(SELECT min_emergency_admins FROM bri.tenant_admin_policies p WHERE p.tenant_id=t) $$", prepare=False)
                migration.execute(governance_gate_patch(), prepare=False)
            raise AssertionError('unrecognised gate committed')
        except psycopg.Error as exc:
            assert 'unrecognised administrator-count gate' in str(exc), exc
        assert owner.execute("SELECT to_regprocedure('bri.later_gate(text)')").fetchone() == (None,)
    print('PASS ingestion 0030-0040: unprotected re-introduces count gates (detected); qualified rollout path '
          'patches them in the same transaction; an unrecognised gate cannot commit')


if __name__ == '__main__':
    qualify()
    ingestion_order()
