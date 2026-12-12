"""Pinned hosted installation of customer administration (IAM 0003-0008); 0009 separately.

Run by the Owner in WSL from a clean checkout of the reviewed revision. Credentials are read
only from the existing private BRI/.env.local (MIGRATION_DATABASE_URL for postgres,
BRI_MIGRATION_ROLE_DATABASE_URL for bri_migrator); they are never printed or logged.

  package                         print the manifest and its digest (no connection)
  preflight                       read-only checks of the exact hosted state (no writes)
  install --approve-install D     core 0003-0008 in the qualified order; D = core digest
  install-insight --approve-install D   optional 0009 after core; D = insight digest
  install-ai-controls --approve-install D   AI Gateway controls (db/ai_changes/0001) after core

The order and transaction boundaries are exactly those of the binding qualification
(tests/demo09_customer_lifecycle_pg.replay and tests/demo11_platform_insight_pg).
Each file commits in its own transaction; every readback runs after the commit it checks.
Any failure stops immediately: keep runtime flags off and reconcile, never retry blindly.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from scripts.demo03_readonly_readiness import PROJECT, connect, environment  # noqa: E402
from scripts.demo08 import customer_iam_install as iam  # noqa: E402

FOLDER = ROOT / 'db/iam_changes'
# (file, kind): 'apply' commits in its own transaction; 'readback' runs after that commit.
CORE = (('0005_customer_directory.sql', 'apply'),
        ('0006_customer_lifecycle.sql', 'apply'), ('0006_customer_lifecycle_readback.sql', 'readback'),
        ('0007_administrator_governance.sql', 'apply'), ('0006_customer_lifecycle_readback.sql', 'readback'),
        ('0008_administrator_suspension_recovery.sql', 'apply'),
        ('0008_administrator_suspension_recovery_readback.sql', 'readback'))
INSIGHT = (('0009_platform_customer_insight.sql', 'apply'), ('0009_platform_customer_insight_readback.sql', 'readback'))
# AI Gateway controls (db/ai_changes); separate, needed only before paid inference.
AI_CONTROLS = (('../ai_changes/0001_ai_gateway_controls.sql', 'apply'),
               ('0008_administrator_suspension_recovery_readback.sql', 'readback'))
# DEMO-14 amendment of b7dd8389…: accepts only the provider-managed creator edge on the login.
ACCEPTED_IAM_MANIFEST = '4323a11ec9a5dfedb1d28dc857454deddfb6fd118d50db78f1bfb2af30ec3644'
PROBES = {
    '0003': "to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)') IS NOT NULL",
    '0004': "to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NOT NULL",
    '0005': "to_regprocedure('bri.read_platform_customers(uuid,uuid,text,text)') IS NOT NULL",
    '0006': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='create_platform_customer')",
    '0008': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='customer_platform_authority')",
    '0009': "EXISTS(SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname='read_platform_customer_profiles')",
}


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
    core = [found[k] for k in ('0003', '0004', '0005', '0006', '0008')]
    if core == [False] * 5:
        plan = 'iam-0003-0004 + core'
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
    return {'state': found, 'plan': plan, 'existing_tenants': tenants}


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
    modes.add_parser('preflight')
    for name in ('install', 'install-insight', 'install-ai-controls'):
        modes.add_parser(name).add_argument('--approve-install', required=True)
    args = parser.parse_args()
    core, insight, ai = manifest(CORE), manifest(INSIGHT), manifest(AI_CONTROLS)
    if args.mode == 'package':
        print(json.dumps({'accepted_iam_manifest': ACCEPTED_IAM_MANIFEST, 'core': core, 'insight_0009': insight,
                          'ai_gateway_controls': ai}, indent=2))
        return 0
    if any(n.startswith('PG') or n in ('SSLKEYLOGFILE', 'LD_PRELOAD', 'LD_AUDIT') for n in os.environ):
        print('STOP: unset PG*/SSLKEYLOGFILE/LD_* variables first')
        return 2
    expected = {'install': core['sha256'], 'install-insight': insight['sha256'],
                'install-ai-controls': ai['sha256']}.get(args.mode)
    if expected and not hmac.compare_digest(args.approve_install, expected):
        print('STOP: approval digest does not match the reviewed package')
        return 2
    try:
        values = environment()
        with connect(values, 'MIGRATION_DATABASE_URL', 'postgres') as owner, \
             connect(values, 'BRI_MIGRATION_ROLE_DATABASE_URL', 'bri_migrator') as migrator:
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
                apply(migrator, CORE)
            elif args.mode == 'install-insight':
                if result['plan'] != 'core already installed' or result['state']['0009']:
                    raise RuntimeError('0009 requires installed core and no prior 0009')
                apply(migrator, INSIGHT)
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
