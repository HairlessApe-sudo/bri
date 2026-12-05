"""Private backup and isolated restore; never restore to a supplied remote DSN."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import re
from uuid import uuid4
from scripts.demo04.owner_appointment import write_packet
from .execution import private_file, run_private, service_environment, pg_environment
from .rollout import canonical, PROJECT


APPLICATION_ARCHIVE_SCOPE = {
    'format':'bri-application-schema-v1',
    'schemas':['bri'],
    'provider_schemas_included':False,
    'recovery':'schema/data only; NOLOGIN placeholders; no owner/ACL restoration',
    'provider_full_project_recovery':'separate Owner readiness prerequisite',
}

# Catalog-tracked dependencies only. Deferred/dynamic function bodies also need
# pinned source review and the actual isolated application checks; no general
# claim that pg_depend exhaustively analyzes procedural source is made.
EXTERNAL_DEPENDENCIES_SQL = """SELECT coalesce(jsonb_agg(DISTINCT jsonb_build_object(
 'type',referenced.type,'schema',referenced.schema,'identity',referenced.identity)), '[]'::jsonb)
 FROM pg_catalog.pg_depend d
 CROSS JOIN LATERAL pg_catalog.pg_identify_object(d.classid,d.objid,d.objsubid) dependent
 CROSS JOIN LATERAL pg_catalog.pg_identify_object(d.refclassid,d.refobjid,d.refobjsubid) referenced
 WHERE dependent.schema='bri' AND (
 (referenced.schema IS NOT NULL AND referenced.schema NOT IN ('bri','pg_catalog','information_schema'))
 OR d.refclassid='pg_catalog.pg_extension'::regclass)"""


def validate_archive_scope(backup, receipt=None):
    if backup.get('archive_scope') != APPLICATION_ARCHIVE_SCOPE or backup.get('external_dependencies') != []:
        raise ValueError('Exact application-only archive scope and dependency closure required')
    if receipt is not None and (receipt.get('archive_scope') != APPLICATION_ARCHIVE_SCOPE
            or receipt.get('external_dependencies') != [] or receipt.get('backup_sha256') != backup.get('dump_sha256')):
        raise ValueError('Recovery must bind the same application-only archive scope')


def validate_backup_versions(server_version_num, client_version):
    match = re.fullmatch(r'pg_dump \(PostgreSQL\) (\d+)\.\d+(?:[^\n]*)?',client_version.strip())
    major = int(server_version_num)//10000
    if not match or int(match[1]) != major:
        raise ValueError('Matching PostgreSQL major pg_dump required before backup; hosted target requires 17')
    return major


def backup(servicefile, service, output, pg_bin):
    env = pg_environment(pg_bin,service_environment(servicefile,service))
    query = """SELECT json_build_object('database',current_database(),'user',session_user,'server_version_num',current_setting('server_version_num')::integer,
 'external_dependencies',("""+EXTERNAL_DEPENDENCIES_SQL+"""),
 'ledger',(SELECT json_agg(json_build_object('version',version,'checksum',checksum) ORDER BY version) FROM bri.schema_migrations),
 'roles',(SELECT json_agg(rolname) FROM pg_roles WHERE rolname NOT LIKE 'pg_%'),
 'appointment',(SELECT json_build_object('request_id',c.request_id,'audit_id',c.audit_id)
 FROM bri.am7_consumed c JOIN bri.security_audit_events a ON a.event_id=c.audit_id
 JOIN bri.auth_identity_links i ON i.principal_id=a.subject_principal_id
 JOIN bri.platform_superadmins s ON s.principal_id=i.principal_id
 WHERE c.operation='appoint' AND a.event_type='platform.am7.appoint' AND a.outcome='success' AND a.request_id=c.request_id
 AND i.auth_user_id='0b7ebbdb-dadd-4ede-91df-4cc5243aac80' AND i.auth_issuer='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1'
 AND i.status='active' AND s.status='active'))"""
    def read():
        result = subprocess.run([str(pg_bin/'psql'),'-X','-A','-t','-v','ON_ERROR_STOP=1','-c',query],env={**env,'PGOPTIONS':'-c default_transaction_read_only=on'},capture_output=True,check=False)
        if result.returncode:
            raise ValueError('Private read-only backup preflight failed')
        return json.loads(result.stdout)
    before = read()
    if before['database'] != 'postgres' or before['user'] != 'postgres':
        raise ValueError('Backup target identity')
    version = subprocess.run([str(pg_bin/'pg_dump'),'--version'],env=env,capture_output=True,check=False)
    if version.returncode:
        raise ValueError('pg_dump version unavailable')
    major = validate_backup_versions(before['server_version_num'],version.stdout.decode('ascii'))
    if before['external_dependencies'] != []:
        raise ValueError('Application schema has external archive dependencies; stop for scoped recovery readiness')
    write_packet(output,{'backup.dump':'','backup.json':'','ledger.json':canonical(before['ledger'])+'\n'})
    run_private([str(pg_bin/'pg_dump'),'--format=custom','--schema=bri','--strict-names','--file',str(output/'backup.dump')],env)
    if before != read():
        raise ValueError('Ledger or roles changed during backup')
    metadata = dict(project_ref=PROJECT,database='postgres',server_major=major,ledger=before['ledger'],roles=before['roles'],appointment=before['appointment'],
                    archive_scope=APPLICATION_ARCHIVE_SCOPE,external_dependencies=before['external_dependencies'],
                    dump_sha256=sha256((output/'backup.dump').read_bytes()).hexdigest())
    (output/'backup.json').write_text(canonical(metadata)+'\n')
    return metadata


def rehearse(directory, pg_bin):
    if any(k.startswith('PG') for k in os.environ):
        raise ValueError('Unset inherited PostgreSQL overrides before isolated restore')
    import psycopg
    from psycopg import sql
    private_file(directory/'backup.dump')
    private_file(directory/'backup.json')
    metadata = json.loads((directory/'backup.json').read_text())
    if metadata['project_ref'] != PROJECT or sha256((directory/'backup.dump').read_bytes()).hexdigest() != metadata['dump_sha256']:
        raise ValueError('Backup drift or target mismatch')
    validate_archive_scope(metadata)
    env = pg_environment(pg_bin,{k:v for k,v in os.environ.items() if not k.startswith('PG')})
    for program in ('pg_restore','initdb'):
        version = subprocess.run([str(pg_bin/program),'--version'],env=env,capture_output=True,check=False)
        if version.returncode:
            raise ValueError('Matching PostgreSQL recovery tools unavailable')
        validate_backup_versions(metadata['server_major']*10000,version.stdout.decode('ascii').replace(program+' ','pg_dump ',1))
    # tempfile honors the configured private scratch TMPDIR. No remote target argument exists.
    with tempfile.TemporaryDirectory(prefix='demo05-recovery-') as td:
        root = Path(td)
        data, sock = root/'data',root/'socket'
        sock.mkdir(mode=0o700)
        run_private([str(pg_bin/'initdb'),'-D',str(data),'-U','recovery_owner','--auth=trust','--no-locale','-E','UTF8'],env)
        started = False
        try:
            run_private([str(pg_bin/'pg_ctl'),'-D',str(data),'-l',str(root/'server.log'),'-o',f"-k {sock} -h '' -p 5432 -c unix_socket_permissions=0700 -c timezone=UTC -c jit=off",'-w','start'],env)
            started = True
            with psycopg.connect(host=str(sock),user='recovery_owner',dbname='postgres',autocommit=True) as db:
                for name in metadata['roles']:
                    if not db.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(name,)).fetchone():
                        db.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(name)))
                db.execute('CREATE DATABASE recovery')
            env.update(PGHOST=str(sock),PGPORT='5432',PGUSER='recovery_owner',PGDATABASE='recovery')
            # pg_restore --schema filters out the archive's namespace-creation
            # entry (its namespace is '-'). Create only this selected app schema
            # in the new isolated database, then keep the restore filter strict.
            run_private([str(pg_bin/'psql'),'-X','-v','ON_ERROR_STOP=1','-c','CREATE SCHEMA bri'],env)
            run_private([str(pg_bin/'pg_restore'),'--exit-on-error','--schema=bri','--strict-names','--no-owner','--no-privileges','--dbname=recovery',str(directory/'backup.dump')],env)
            with psycopg.connect(host=str(sock),user='recovery_owner',dbname='recovery',autocommit=True) as db:
                restored = [{'version':v,'checksum':c} for v,c in db.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()]
                if restored != metadata['ledger']:
                    raise ValueError('Restored ledger mismatch')
                external = db.execute(EXTERNAL_DEPENDENCIES_SQL).fetchone()[0]
                if external != [] or db.execute("SELECT EXISTS(SELECT FROM pg_namespace WHERE nspname IN ('auth','storage','extensions'))").fetchone()[0]:
                    raise ValueError('Application-only recovery scope or dependency closure failed')
            receipt = dict(backup_sha256=metadata['dump_sha256'],project_ref=PROJECT,ledger=restored,
                           isolated_restore=True,archive_scope=APPLICATION_ARCHIVE_SCOPE,external_dependencies=external,
                           scope='bri application data/schema/ledger only; no provider/Auth/storage/ownership/ACL recovery')
            fd = os.open(directory/'recovery.json',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'w') as stream:
                stream.write(canonical(receipt)+'\n')
            return receipt
        finally:
            if started:
                run_private([str(pg_bin/'pg_ctl'),'-D',str(data),'-m','immediate','-w','stop'],env)
