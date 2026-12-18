"""Pinned hosted installation of customer administration (IAM 0003-0008); 0009 separately.

Run by the Owner in WSL from a clean checkout of the reviewed revision. Connections use the
existing verified private libpq service file (mode 0600, TLS verify-full, absolute CA, private
passfile; validated by scripts/demo05/operations/execution.py before any connection):
--owner-service (e.g. bri-demo04-owner, user postgres) and --migrator-service (user bri_migrator).
Credentials stay in the passfile; nothing is read into this process or printed.

  package                         print the manifest and its digest (no connection)
  preflight                       read-only checks of the exact hosted state (no writes)
  install --approve-install D     core 0003-0008 in the qualified order; D = core digest
  install-insight --approve-install D   optional 0009 after core; D = insight digest
  install-ai-controls --approve-install D   AI Gateway controls (db/ai_changes/0001) after core
  install-authority --approve-install D     0010 platform customer authority after 0009; D = authority digest
  install-onboarding --approve-install D    0011 customer administrator onboarding after 0010; D = onboarding digest
  install-communications --approve-install D  0012 onboarding communications and platform audit after 0011; D = digest
  install-workspace --approve-install D  0013 customer workspace foundation (DB-6) after 0012; D = workspace digest
  install-commercial --approve-install D  0014 customer service state and BRS commercial integration (DB-7) after 0013

The order and transaction boundaries are exactly those of the binding qualification
(tests/demo09_customer_lifecycle_pg.replay and tests/demo11_platform_insight_pg).
Each file commits in its own transaction; every readback runs after the commit it checks.
Any failure stops immediately: keep runtime flags off and reconcile, never retry blindly.
"""
import argparse
import hashlib
import re
import hmac
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from scripts.demo03_readonly_readiness import PROJECT  # noqa: E402
from scripts.demo05.operations.execution import service_environment  # noqa: E402
from scripts.demo08 import customer_iam_install as iam  # noqa: E402

FOLDER = ROOT / 'db/iam_changes'
# (file, kind): 'apply' commits in its own transaction; 'readback' runs after that commit.
CORE = (('0005_customer_directory.sql', 'apply'),
        ('0006_customer_lifecycle.sql', 'apply'), ('0006_customer_lifecycle_readback.sql', 'readback'),
        ('0007_administrator_governance.sql', 'apply'), ('0006_customer_lifecycle_readback.sql', 'readback'),
        ('0008_administrator_suspension_recovery.sql', 'apply'),
        ('0008_administrator_suspension_recovery_readback.sql', 'readback'))
INSIGHT = (('0009_platform_customer_insight.sql', 'apply'), ('0009_platform_customer_insight_readback.sql', 'readback'))
# Release 1 permanent correction: platform authority without customer membership (after 0009).
AUTHORITY = (('0010_platform_customer_authority.sql', 'apply'), ('0009_platform_customer_insight_readback.sql', 'readback'))
# Release 2 customer administrator onboarding (after 0010): owner-installed account reader, then the migrator package.
ONBOARDING = (('0011_customer_account_reader.sql', 'owner-apply'), ('0011_customer_admin_onboarding.sql', 'apply'),
              ('0011_customer_admin_onboarding_readback.sql', 'readback'), ('0009_platform_customer_insight_readback.sql', 'readback'))
# Release 2 completion (after 0011): onboarding communication audit and the platform audit history reader.
COMMUNICATIONS = (('0012_customer_admin_communications.sql', 'apply'),
                  ('0012_customer_admin_communications_readback.sql', 'readback'),
                  ('0011_customer_admin_onboarding_readback.sql', 'readback'),
                  ('0009_platform_customer_insight_readback.sql', 'readback'))
# Release 4 (DB-6, after 0012): customer modules, customer administration, knowledge library.
WORKSPACE = (('0013_customer_workspace_foundation.sql', 'apply'),
             ('0013_customer_workspace_foundation_readback.sql', 'readback'),
             ('0012_customer_admin_communications_readback.sql', 'readback'),
             ('0011_customer_admin_onboarding_readback.sql', 'readback'),
             ('0009_platform_customer_insight_readback.sql', 'readback'))
# Stage B (DB-7, after 0013): customer suspension and the BRS commercial integration.
COMMERCIAL = (('0014_commercial_integration.sql', 'apply'),
              ('0014_commercial_integration_readback.sql', 'readback'),
              ('0013_customer_workspace_foundation_readback.sql', 'readback'),
              ('0012_customer_admin_communications_readback.sql', 'readback'),
              ('0011_customer_admin_onboarding_readback.sql', 'readback'),
              ('0009_platform_customer_insight_readback.sql', 'readback'))
# AI Gateway controls (db/ai_changes); separate, needed only before paid inference.
AI_CONTROLS = (('../ai_changes/0001_ai_gateway_controls.sql', 'apply'),
               ('0008_administrator_suspension_recovery_readback.sql', 'readback'))
# DEMO-14 amendments of b7dd8389…: provider creator edge (4323a11e…), then provider PUBLIC objects (A5).
ACCEPTED_IAM_MANIFEST = '255eaff15b37f2fa5cf55900eeb15d5132b0fd71952af9bd7eb2a179a4844f7a'
PROBES = {
    '0003': "to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)') IS NOT NULL",
    '0004': "to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NOT NULL",
    '0005': "to_regprocedure('bri.read_platform_customers(uuid,uuid,text,text)') IS NOT NULL",
    '0006': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='create_platform_customer')",
    '0008': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='customer_platform_authority')",
    '0009': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='read_platform_customer_profiles')",
    '0010': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='customer_platform_authority' "
            "AND prosrc NOT LIKE '%auth_tenant_memberships%')",
    '0011': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='prepare_customer_admins')",
    '0012': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='read_platform_audit')",
    '0013': "to_regclass('bri.customer_modules') IS NOT NULL",
    '0014': "to_regclass('bri.customer_service_state') IS NOT NULL",
}


def service_connect(service_file, service, role):
    """Connect through the validated private service only; inherited PG* settings are ignored."""
    import psycopg
    env = service_environment(Path(service_file), service, role)
    saved = dict(os.environ)
    try:
        os.environ.clear(); os.environ.update(env)
        conn = psycopg.connect(f'service={service}', options='-c default_transaction_read_only=on', autocommit=True)
    finally:
        os.environ.clear(); os.environ.update(saved)
    who = conn.execute("SELECT current_database(), session_user, current_user, current_setting('server_version_num')::int / 10000").fetchone()
    if who != ('postgres', role, role, 17) or not conn.pgconn.ssl_in_use:
        conn.close()
        raise RuntimeError(f'Unexpected session for service {service}')
    return conn


def manifest(steps):
    names = sorted({name for name, _ in steps})
    files = {name: hashlib.sha256((FOLDER / name).read_bytes()).hexdigest() for name in names}
    sequence = [f'{kind}:{name}' for name, kind in steps]
    digest = hashlib.sha256(json.dumps({'files': files, 'sequence': sequence}, sort_keys=True).encode()).hexdigest()
    return {'project': PROJECT, 'files': files, 'sequence': sequence, 'sha256': digest}


def state(owner):
    return {key: owner.execute(f'SELECT {probe}').fetchone()[0] for key, probe in PROBES.items()}


def restricted_login_ok(owner):
    return owner.execute(
        "SELECT EXISTS(SELECT FROM pg_roles r WHERE rolname='bri_customer_admin_api' AND rolcanlogin "
        "AND NOT (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) "
        "AND NOT EXISTS(SELECT FROM pg_auth_members m WHERE (m.member=r.oid OR m.roleid=r.oid) "
        "AND NOT coalesce(m.roleid=r.oid AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres') "
        "AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin') "
        "AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false)))").fetchone()[0]


# DEMO-14 A5: the exact provider-object exemption used by every relation scan in the 0004/0006/0008 checks.
PROVIDER_PUBLIC_EXEMPTION = (
    "NOT (n.nspname !~ '^bri' AND NOT has_schema_privilege(admin_role,n.oid,'USAGE')\n"
    "             AND EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=c.oid\n"
    "                         AND d.refclassid='pg_extension'::regclass AND d.deptype='e')\n"
    "             AND NOT EXISTS (SELECT FROM aclexplode(c.relacl) x WHERE x.grantee=admin_role::regrole::oid)\n"
    "             AND NOT EXISTS (SELECT FROM pg_attribute a, aclexplode(a.attacl) x\n"
    "                             WHERE a.attrelid=c.oid AND x.grantee=admin_role::regrole::oid))")


def login_relation_exposure(owner):
    """Read-only: relations the readbacks would reject for the restricted login (must be empty before install)."""
    sql = ("WITH r(admin_role) AS (SELECT 'bri_customer_admin_api'::name) "
           "SELECT n.nspname||'.'||c.relname FROM r, pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
           "WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f') "
           "AND (has_any_column_privilege(admin_role,c.oid,'SELECT,INSERT,UPDATE,REFERENCES') "
           "OR has_table_privilege(admin_role,c.oid,'DELETE,TRUNCATE,TRIGGER') "
           "OR CASE WHEN current_setting('server_version_num')::int >= 170000 "
           "THEN has_table_privilege(admin_role,c.oid,'MAINTAIN') ELSE false END) "
           "AND " + PROVIDER_PUBLIC_EXEMPTION + " ORDER BY 1")
    return [row[0] for row in owner.execute(sql).fetchall()]


def login_function_exposure(owner):
    """Read-only forecast for 0004: once 0004 grants USAGE on schema bri, the readback rejects every function
    the login can execute there (or in any schema it already uses). Before 0004 nothing may qualify."""
    sql = ("SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')' "
           "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
           "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
           "AND (n.nspname='bri' OR has_schema_privilege('bri_customer_admin_api',n.oid,'USAGE')) "
           "AND has_function_privilege('bri_customer_admin_api',p.oid,'EXECUTE') ORDER BY 1")
    return [row[0] for row in owner.execute(sql).fetchall()]


ISSUER_PATTERN = r'^https://[a-z0-9]{20}\.supabase\.co/auth/v1$'


def runtime_prerequisites(owner):
    """Read-only. Production data the qualified functions require but no migration creates (the harnesses
    supply them). Returns the list of missing prerequisites; empty means the runtime can work."""
    missing = []
    issuers = [r[0] for r in owner.execute(
        "SELECT DISTINCT i.auth_issuer FROM bri.platform_superadmins g JOIN bri.auth_principals p USING(principal_id) "
        "JOIN bri.auth_identity_links i USING(principal_id) WHERE g.status='active' AND p.status='active' "
        "AND p.deletion_requested_at IS NULL AND i.status='active' AND i.provider_type='native' "
        "AND i.auth_subject=i.auth_user_id::text ORDER BY 1").fetchall()]
    if not issuers:
        missing.append('active native platform superadmin')
    elif len(issuers) > 1 or not re.match(ISSUER_PATTERN, issuers[0]):
        missing.append(f'single Supabase Auth issuer for platform superadmins (found {len(issuers)})')
    pinned = [r[0] for r in owner.execute('SELECT issuer FROM bri.provider_event_source').fetchall()]
    if len(issuers) == 1 and pinned != issuers:
        missing.append('Auth issuer pinned in bri.provider_event_source' + (' (pinned issuer differs)' if pinned else ''))
    if owner.execute('SELECT count(*) FROM bri.client_governance_fence WHERE id').fetchone() != (1,):
        missing.append('bri.client_governance_fence row')
    orphaned = [r[0] for r in owner.execute(
        'SELECT t.tenant_id FROM bri.tenants t WHERE NOT EXISTS (SELECT FROM bri.tenant_admin_policies p '
        'WHERE p.tenant_id=t.tenant_id) ORDER BY 1').fetchall()]
    if orphaned:  # the directory joins tenant_admin_policies: such a customer would silently not be listed
        missing.append(f'tenant_admin_policies for {orphaned[:10]}')
    return missing


def preflight(owner, migrator):
    """Read-only. Returns the plan; raises on anything outside the reviewed starting points."""
    iam.verify_predecessor_catalog(owner, migrator)  # PG17, migrator privileges, bootstrap, AM7 checksums
    if not (owner.pgconn.ssl_in_use and migrator.pgconn.ssl_in_use):
        raise RuntimeError('TLS required')
    if iam.manifest(iam.artifacts())['sha256'] != ACCEPTED_IAM_MANIFEST:
        raise RuntimeError('Accepted IAM manifest changed')
    found = state(owner)
    if not restricted_login_ok(owner):
        raise RuntimeError('Restricted login bri_customer_admin_api missing or over-privileged (Owner creates it first)')
    exposed = login_relation_exposure(owner)
    if exposed:  # what the 0004/0006/0008 checks would reject; found before any change, not during one
        raise RuntimeError(f'Restricted login holds relation privileges the readbacks reject: {exposed[:10]}')
    core = [found[k] for k in ('0003', '0004', '0005', '0006', '0008')]
    if not owner.execute("SELECT has_database_privilege('bri_customer_admin_api', current_database(), 'CONNECT')").fetchone()[0]:
        raise RuntimeError('Restricted login cannot connect to the database (RT-1 would fail): stop')
    if not found['0004']:
        executable = login_function_exposure(owner)
        if executable:  # the 0004 readback would reject these after its USAGE grant
            raise RuntimeError(f'Restricted login could execute functions the 0004 readback rejects: {executable[:10]}')
    if core == [False] * 5:
        plan = 'iam-0003-0004 + core'
    elif core == [True, False, False, False, False]:
        # 0003 committed in its own owner transaction, 0004 rolled back (DEMO-14 A5). Continue only if the
        # committed reader is byte-identical to the accepted 0003 and holds exactly the accepted ACL.
        reader_matches_0003(owner)
        plan = 'iam-0004 + core'
    elif core == [True, True, False, False, False]:
        plan = 'core'
    elif all(core):
        plan = 'core already installed'
    else:
        raise RuntimeError(f'Partial installation {found}: reconcile, do not install')
    # Existing customers (ids only), so the onboarding roster never duplicates a tenant.
    tenants = [row[0] for row in owner.execute(
        "SELECT tenant_id FROM bri.tenants WHERE tenant_id IN ('tenant-synth-noordlicht','tenant-brs') "
        "OR tenant_id LIKE 'tenant-%' ORDER BY tenant_id LIMIT 50").fetchall()]
    return {'state': found, 'plan': plan, 'existing_tenants': tenants,
            'runtime_prerequisites_missing': runtime_prerequisites(owner)}


def _reader_body() -> str:
    sql = (FOLDER / '0003_customer_identity_reader.sql').read_text()
    start = sql.index('AS $$') + len('AS $$')
    return sql[start:sql.index('$$;', start)]


def reader_matches_0003(owner):
    expected = hashlib.sha256(_reader_body().encode()).hexdigest()
    row = owner.execute(
        "SELECT encode(sha256(convert_to(p.prosrc,'UTF8')),'hex'), p.prosecdef, pg_get_userbyid(p.proowner), "
        "array_to_string(p.proconfig, ','), "
        "has_function_privilege('bri_app', p.oid, 'EXECUTE'), has_function_privilege('bri_migrator', p.oid, 'EXECUTE'), "
        "has_function_privilege('bri_customer_admin_api', p.oid, 'EXECUTE') "
        "FROM pg_proc p WHERE p.oid = to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)')").fetchone()
    if row != (expected, True, 'postgres', 'search_path=pg_catalog, pg_temp', False, True, False):
        raise RuntimeError('Committed 0003 reader does not match the accepted definition: reconcile, do not install')


def install_0004(migrator):
    """Second half of the accepted IAM installer (0004 + readback in one migrator transaction)."""
    files = iam.artifacts()
    if migrator.execute('SELECT current_database(),session_user,current_user').fetchone() != ('postgres', 'bri_migrator', 'bri_migrator'):
        raise RuntimeError('Unexpected installation identity')
    with migrator.transaction():
        migrator.execute('SET TRANSACTION READ WRITE')
        migrator.execute("SET LOCAL statement_timeout='15s'")
        migrator.execute(files[iam.FILES[1]].decode(), prepare=False)
        migrator.execute(files[iam.FILES[2]].decode(), prepare=False)


def apply(migrator, steps):
    for name, kind in steps:
        sql = (FOLDER / name).read_text()
        with migrator.transaction():
            migrator.execute('SET TRANSACTION READ WRITE')
            migrator.execute("SET LOCAL statement_timeout='30s'")
            migrator.execute(sql, prepare=False)
        print(f'committed {kind}: {name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('package')
    for name in ('preflight', 'install', 'install-insight', 'install-ai-controls', 'install-authority', 'install-onboarding',
                 'install-communications', 'install-workspace', 'install-commercial'):
        sub = modes.add_parser(name)
        sub.add_argument('--service-file', required=True)
        sub.add_argument('--owner-service', required=True)
        sub.add_argument('--migrator-service', required=True)
        if name != 'preflight':
            sub.add_argument('--approve-install', required=True)
    args = parser.parse_args()
    core, insight, ai, authority = manifest(CORE), manifest(INSIGHT), manifest(AI_CONTROLS), manifest(AUTHORITY)
    onboarding, communications, workspace = manifest(ONBOARDING), manifest(COMMUNICATIONS), manifest(WORKSPACE)
    commercial = manifest(COMMERCIAL)
    if args.mode == 'package':
        print(json.dumps({'accepted_iam_manifest': ACCEPTED_IAM_MANIFEST, 'core': core, 'insight_0009': insight,
                          'ai_gateway_controls': ai, 'platform_authority_0010': authority,
                          'customer_onboarding_0011': onboarding,
                          'customer_communications_0012': communications,
                          'customer_workspace_0013': workspace,
                          'commercial_integration_0014': commercial}, indent=2))
        return 0
    if any(n in ('SSLKEYLOGFILE', 'LD_PRELOAD', 'LD_AUDIT') for n in os.environ):
        print('STOP: unset SSLKEYLOGFILE/LD_* variables first')
        return 2
    expected = {'install': core['sha256'], 'install-insight': insight['sha256'],
                'install-ai-controls': ai['sha256'], 'install-authority': authority['sha256'],
                'install-onboarding': onboarding['sha256'],
                'install-communications': communications['sha256'],
                'install-workspace': workspace['sha256'],
                'install-commercial': commercial['sha256']}.get(args.mode)
    if expected and not hmac.compare_digest(getattr(args, 'approve_install', ''), expected):
        print('STOP: approval digest does not match the reviewed package')
        return 2
    try:
        with service_connect(args.service_file, args.owner_service, 'postgres') as owner, \
             service_connect(args.service_file, args.migrator_service, 'bri_migrator') as migrator:
            result = preflight(owner, migrator)
            print(json.dumps(result))
            if args.mode == 'preflight':
                return 0
            if args.mode == 'install':
                if result['plan'] == 'core already installed':
                    print('Nothing to do.')
                    return 0
                if result['plan'] == 'iam-0003-0004 + core':
                    iam.install(owner, migrator, iam.artifacts())
                    print('committed accepted IAM 0003/0004 (+readback)')
                elif result['plan'] == 'iam-0004 + core':
                    install_0004(migrator)
                    print('committed accepted IAM 0004 (+readback); 0003 already present and verified')
                apply(migrator, CORE)
            elif args.mode == 'install-insight':
                if result['plan'] != 'core already installed' or result['state']['0009']:
                    raise RuntimeError('0009 requires installed core and no prior 0009')
                apply(migrator, INSIGHT)
            elif args.mode == 'install-onboarding':
                if result['plan'] != 'core already installed' or not result['state']['0010'] or result['state']['0011']:
                    raise RuntimeError('0011 requires installed core and 0010, and no prior 0011')
                name = ONBOARDING[0][0]
                with owner.transaction():  # infrastructure owner, like 0003
                    owner.execute('SET TRANSACTION READ WRITE')
                    owner.execute("SET LOCAL statement_timeout='30s'")
                    owner.execute((FOLDER / name).read_text(), prepare=False)
                print(f'committed owner-apply: {name}')
                apply(migrator, ONBOARDING[1:])
            elif args.mode == 'install-communications':
                if result['plan'] != 'core already installed' or not result['state']['0011'] or result['state']['0012']:
                    raise RuntimeError('0012 requires installed core and 0011, and no prior 0012')
                apply(migrator, COMMUNICATIONS)
            elif args.mode == 'install-workspace':
                if result['plan'] != 'core already installed' or not result['state']['0012'] or result['state']['0013']:
                    raise RuntimeError('0013 requires installed core and 0012, and no prior 0013')
                apply(migrator, WORKSPACE)
            elif args.mode == 'install-commercial':
                if result['plan'] != 'core already installed' or not result['state']['0013'] or result['state']['0014']:
                    raise RuntimeError('0014 requires installed core and 0013, and no prior 0014')
                apply(migrator, COMMERCIAL)
            elif args.mode == 'install-authority':
                if result['plan'] != 'core already installed' or not result['state']['0009'] or result['state']['0010']:
                    raise RuntimeError('0010 requires installed core and 0009, and no prior 0010')
                apply(migrator, AUTHORITY)
            else:
                if result['plan'] != 'core already installed' or owner.execute(
                        "SELECT to_regclass('bri.ai_spend') IS NOT NULL").fetchone()[0]:
                    raise RuntimeError('AI controls require installed core and no prior installation')
                apply(migrator, AI_CONTROLS)
            print(json.dumps({'after': state(owner)}))
    except Exception as exc:
        print(f'STOP ({type(exc).__name__}: {exc}): keep runtime flags off; reconcile exact state without retry.')
        return 2
    print('Installed. Runtime remains disabled until its flags are set separately.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
