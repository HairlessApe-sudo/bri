"""Fail-closed service qualification and per-file runner-owned transactions."""
import configparser
from pathlib import Path
import os
import re
import stat
import subprocess
from hashlib import sha256
from .rollout import ROOT, PROJECT, ledger_digest


PG17_BIN = Path('/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin')
PG17_LIB = Path('/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/x86_64-linux-gnu')


def pg_environment(pg_bin, env):
    """Only the independently qualified extracted17 toolchain gets its exact libs."""
    prepared17 = Path(pg_bin).resolve() == PG17_BIN
    for name,value in env.items():
        if name.startswith('LD_') and value and not (
                name == 'LD_LIBRARY_PATH' and prepared17 and value == str(PG17_LIB)):
            raise ValueError('Unreviewed dynamic-loader environment forbidden')
    if env.get('SSLKEYLOGFILE'):
        raise ValueError('TLS key logging forbidden')
    clean = {k:v for k,v in env.items() if not k.startswith('LD_')}
    if prepared17:
        clean['LD_LIBRARY_PATH'] = str(PG17_LIB)
    return clean


def validate_service(values, role='postgres'):
    if role not in {'postgres','bri_migrator'}:
        raise ValueError('Unqualified connection role')
    allowed = {'host','port','dbname','user','sslmode','sslrootcert','passfile'}
    direct = values.get('host') == f'db.{PROJECT}.supabase.co' and values.get('user') == role
    pool = values.get('host') == 'aws-1-eu-west-1.pooler.supabase.com' and values.get('user') == f'{role}.{PROJECT}'
    if (set(values)-allowed or not (direct or pool) or values.get('port') != '5432'
            or values.get('dbname') != 'postgres' or values.get('sslmode') != 'verify-full'
            or ('passfile' in values and not Path(values['passfile']).is_absolute())
            or not Path(values.get('sslrootcert','')).is_absolute()):
        raise ValueError('Unqualified target or connection options')
    return values


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('Private owned regular file required')
    return path


def service_environment(servicefile, service, role='postgres'):
    if os.getenv('SSLKEYLOGFILE'):
        raise ValueError('TLS key logging forbidden')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',service):
        raise ValueError('Service name')
    private_file(servicefile)
    config = configparser.ConfigParser(interpolation=None)
    config.read(servicefile)
    if config.defaults():
        raise ValueError('No inherited service options')
    values = validate_service(dict(config[service]),role)
    if 'passfile' in values:
        private_file(Path(values['passfile']))
    # Do not let PGOPTIONS/PGHOST/PGPASSWORD override the reviewed service.
    env = {k:v for k,v in os.environ.items() if not k.startswith('PG')}
    env.update(PGSERVICEFILE=str(servicefile.resolve()),PGSERVICE=service,PGCONNECT_TIMEOUT='12')
    return env


def ledger_assert(rows):
    return """DO $ledger$ BEGIN
 IF (SELECT encode(sha256(convert_to(string_agg(version||':'||checksum,E'\\n' ORDER BY version COLLATE "C"),'UTF8')),'hex') FROM bri.schema_migrations)
 IS DISTINCT FROM '%s' THEN RAISE EXCEPTION 'exact ledger preflight/postflight failed'; END IF;
END $ledger$;
""" % ledger_digest(rows)


APPOINTMENT = """DO $appointment$ BEGIN
 IF current_database() <> 'postgres' OR session_user <> 'bri_migrator' OR current_user <> 'bri_migrator'
 OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname='bri_migrator' AND rolcanlogin AND rolconnlimit=2
 AND NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication))
 OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member='bri_migrator'::regrole)
 OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles member ON member.oid=m.member JOIN pg_roles grantor ON grantor.oid=m.grantor
 WHERE m.roleid='bri_migrator'::regrole AND NOT (member.rolname='postgres' AND grantor.rolname='supabase_admin'
 AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option))
 OR NOT EXISTS (SELECT FROM bri.am7_consumed c CROSS JOIN bri.auth_identity_links i
 JOIN bri.platform_superadmins s ON s.principal_id=i.principal_id
 WHERE c.operation='appoint' AND c.audit_id IS NOT NULL
 AND i.auth_user_id='0b7ebbdb-dadd-4ede-91df-4cc5243aac80'
 AND i.auth_issuer='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1' AND i.status='active' AND s.status='active')
 OR EXISTS (SELECT FROM bri.am7_permit)
 OR EXISTS (SELECT FROM pg_roles WHERE rolname='bri_am7_platform_executor' AND rolcanlogin)
 OR EXISTS (SELECT FROM pg_stat_activity WHERE usename='bri_am7_platform_executor')
 OR has_schema_privilege('bri_am7_platform_executor','bri','USAGE')
 OR has_function_privilege('bri_am7_platform_executor','bri.am7_execute(uuid,jsonb)','EXECUTE')
 THEN RAISE EXCEPTION 'initial appointment/retirement preflight failed'; END IF;
END $appointment$;
"""


# DEMO-09 governance (0008): every later migration re-applies the administrator-count
# gate patch inside its own transaction, so an ingestion migration can never commit
# an obsolete "two eligible administrators" gate. No-op before 0008 is installed.
GOVERNANCE_GATE_PATCH = 'db/iam_changes/0008_governance_gate_patch.sql'
GOVERNANCE_GATE_PATCH_SHA256 = '972147a2c62bc7fe6b66ec0c94e8820538ac8ea80c265b868bc8500d0d8c4878'


def governance_gate_patch():
    raw = (ROOT/GOVERNANCE_GATE_PATCH).read_bytes()
    if sha256(raw).hexdigest() != GOVERNANCE_GATE_PATCH_SHA256:
        raise ValueError('Governance gate patch checksum drift')
    return raw.decode('utf-8')


def rollout_sql(plan):
    installed = list(plan['before'])
    output = []
    for row in plan['files']:
        path = (ROOT/row['path']).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('Unsafe rollout source')
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Rollout source checksum drift')
        # Only known new-style migrations: never embed an unreviewed runner transaction.
        text = raw.decode('utf-8')
        if re.search(r'^\s*(BEGIN\s*;|COMMIT\s*;|ROLLBACK\s*;|\\)',text,re.M|re.I):
            raise ValueError('Runner transaction/psql escape in source')
        output.append("BEGIN;\nSET LOCAL lock_timeout='5s';\nSET LOCAL statement_timeout='120s';\nLOCK TABLE bri.schema_migrations IN EXCLUSIVE MODE;\n" + ledger_assert(installed) + APPOINTMENT)
        output.append('-- migration '+row['version']+'\n'+text+'\n')
        output.append('-- governance gate patch (0008)\n'+governance_gate_patch()+'\n')
        output.append("INSERT INTO bri.schema_migrations(version,checksum) VALUES ('%s','%s');\n" % (row['version'],row['sha256']))
        installed.append({'version':row['version'],'checksum':row['sha256']})
        output.append(ledger_assert(installed) + "DO $compat$ BEGIN IF NOT bri.am7_prefix_matches(true) THEN RAISE EXCEPTION 'AM7 compatibility postflight'; END IF; END $compat$;\nCOMMIT;\n")
    output.append(ledger_assert(plan['after']))
    return ''.join(output)


def run_private(argv, env, *, stdout=None):
    # stderr can include connection details or row data: never echo it.
    result = subprocess.run(argv, env=pg_environment(Path(argv[0]).parent,env), stdin=subprocess.DEVNULL, stdout=stdout or subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise ValueError('Private subprocess failed; stop and privately reconcile')
