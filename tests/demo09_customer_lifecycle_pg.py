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
AM7 = Path.home() / '.local/share/bri-dev-02-am15'
BIN = PG17 / 'lib/postgresql/17/bin' if BINDING else Path(os.environ.get('BRI_TEST_PG_BIN', '/usr/lib/postgresql/16/bin'))


class Cluster:
    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix='bri-lifecycle-pg-')
        self.data = Path(self.tmp) / 'data'
        self.as_root = os.geteuid() == 0
        if self.as_root:
            os.chmod(self.tmp, 0o700)
            shutil.chown(self.tmp, 'postgres')
        extra = ['-L', str(PG17 / 'share/postgresql/17')] if BINDING else []
        self._run('initdb', '-D', str(self.data), *extra, '--no-locale', '-E', 'UTF8', '-U', 'postgres', '-A', 'trust')
        self._run('pg_ctl', '-D', str(self.data), '-l', f'{self.tmp}/log', '-o', f"-k {self.tmp} -c listen_addresses=''", '-w', 'start')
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
    setup.execute('CREATE ROLE supabase_admin NOLOGIN; CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; '
                  'CREATE ROLE service_role NOLOGIN; CREATE ROLE bri_app LOGIN NOINHERIT; CREATE ROLE bri_migrator LOGIN NOINHERIT; '
                  'CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT; CREATE SCHEMA bri AUTHORIZATION bri_migrator; '
                  'CREATE SCHEMA auth AUTHORIZATION supabase_admin; GRANT USAGE ON SCHEMA bri TO bri_app')
    setup.execute('CREATE TABLE auth.users(id uuid PRIMARY KEY,email text,email_confirmed_at timestamptz,raw_app_meta_data jsonb,'
                  'is_anonymous boolean,deleted_at timestamptz,banned_until timestamptz); REVOKE ALL ON SCHEMA auth FROM PUBLIC; '
                  'REVOKE ALL ON TABLE auth.users FROM PUBLIC')
    migration = cluster.connect('bri_migrator')
    manifest = json.loads((ROOT / 'architecture/demo04-migration-manifest.json').read_text())
    prefix = manifest['baseline']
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
        print('PASS binding prefix: PostgreSQL 17 + exact AM7 supplemental artifacts (%d files)' % len(prefix))
    for row in ([] if BINDING else prefix):
        if row.get('source') == 'supplemental-reference':
            continue
        sql = (ROOT / row['path']).read_bytes()
        assert hashlib.sha256(sql).hexdigest() == row['sha256'], row['path']
        with migration.transaction():
            migration.execute(sql.decode(), prepare=False)
    if not BINDING:
        migration.execute("CREATE FUNCTION bri.am7_prefix_matches(boolean) RETURNS boolean LANGUAGE sql AS 'SELECT true'; "
                      "CREATE TABLE bri.am7_permit(id int); CREATE TABLE bri.am7_consumed(operation text); "
                      "REVOKE ALL ON FUNCTION bri.am7_prefix_matches(boolean) FROM PUBLIC; "
                      "REVOKE ALL ON bri.am7_permit, bri.am7_consumed FROM PUBLIC")
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
    from scripts.demo07.bootstrap import package
    from scripts.demo08.customer_iam_install import artifacts, install, manifest as iam_manifest
    assert iam_manifest(artifacts())['sha256'] == 'b7dd838903d9668b2e04888c04ff0bcaef695ac04063a46fe2dd319f8012354c'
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
    return owner, migration, platform_uid


def expect_error(connection, sql, params, code):
    try:
        connection.execute(sql, params)
    except psycopg.Error as exc:
        assert exc.sqlstate == code, (exc.sqlstate, str(exc), sql)
        return
    raise AssertionError(f'expected {code}: {sql}')


def qualify():
    with Cluster() as cluster:
        owner, migration, platform_uid = replay(cluster)
        dedicated, app = cluster.connect('bri_customer_admin_api'), cluster.connect('bri_app')
        owner.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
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
        # Suspension of an eligible admin at the minimum is refused (0009 guard); after a provider
        # negative (authenticator removed at Supabase) the account is ineligible and can be suspended.
        with owner.transaction(force_rollback=True):
            try:
                with owner.transaction():
                    owner.execute("UPDATE bri.auth_principals SET status='suspended', status_changed_at=clock_timestamp() WHERE principal_id=%s", (principal_of(first),))
                raise AssertionError('suspension below minimum accepted')
            except psycopg.Error as exc:
                assert exc.sqlstate == '23514', exc.sqlstate
            owner.execute('SELECT bri.record_client_totp_observation(%s,%s,%s,%s,clock_timestamp(),NULL)',
                          ('tenant-brs', principal_of(first), first, ISSUER))
            assert eligible() == 1
            owner.execute("UPDATE bri.auth_principals SET status='suspended', status_changed_at=clock_timestamp() WHERE principal_id=%s", (principal_of(first),))
        checks.append('eligible admin at minimum: direct suspension refused (23514); after provider negative, suspension succeeds')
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

        # bri_app cannot forge lifecycle audit events.
        expect_error(app, "INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome) VALUES ('tenant-brs',%s,%s,'platform.client.activated','success')", (actor, actor), '42501')
        checks.append('bri_app cannot forge lifecycle audit events')

        # Revocation: a revoked platform session cannot create.
        owner.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s', (sid,))
        expect_error(dedicated, create, args('tenant-after-revoke', s=sid), '42501'); checks.append('revoked platform session denied')
        checks += qualify_api(cluster, owner, platform_uid, actor)
        for line in checks:
            print('PASS', line)
        print(f'Customer lifecycle qualification passed ({len(checks)} checks)')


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
        identity = AuthenticatedIdentity(str(platform_uid), str(sid), ISSUER, 'aal1', ('password',))
        verifier.identity = identity
        assert client.post('/v1/platform/customers/tenant-api-demo/activation', headers=auth).status_code in (401, 403)
        checks.append('API: aal1 session cannot operate')
    return checks


if __name__ == '__main__':
    qualify()
