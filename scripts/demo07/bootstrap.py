"""Owner-operated initial bootstrap. Never authenticates or modifies target Auth.

No network/credential read for --help or package. Install/execute require separate
explicit approval flags. Never automatically retry an ambiguous operation.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
from uuid import UUID
from scripts.demo03_readonly_readiness import PROJECT,environment,connect

ROOT=Path(__file__).resolve().parents[2]
FILES=('0001_owner_identity_reader.sql','0002_platform_bootstrap.sql')
ORGANISATION='gcqyotxtrpfnghvsdagi'

def package():
    files={name:hashlib.sha256((ROOT/'db/iam_changes'/name).read_bytes()).hexdigest() for name in FILES}
    digest=hashlib.sha256(''.join(f'{name}:{value}\n' for name,value in files.items()).encode()).hexdigest()
    return {'version':'demo07-initial-bootstrap-v1','project':PROJECT,'organisation':ORGANISATION,'environment':'development','files':files,'sha256':digest}

def inspect(c):
    assert c.pgconn.ssl_in_use
    assert c.execute('SELECT current_database(),session_user,current_user').fetchone()==('postgres','postgres','postgres')
    if c.execute("SELECT to_regclass('bri.iam_installation') IS NOT NULL").fetchone()[0]:
        rows=c.execute('SELECT installation_id::text,project_ref,organisation_ref,environment,package_sha256,consumed_at,principal_id::text FROM bri.iam_installation').fetchall()
        if len(rows)!=1:raise RuntimeError('Conflicting installation state')
        row=rows[0]
        if row[1:5]!=(PROJECT,ORGANISATION,'development',package()['sha256']):raise RuntimeError('Installation/package mismatch')
        return {'installation_id':row[0],'installed':True,'consumed_at':str(row[5]) if row[5] else None,'principal_id':row[6]}
    return {'installed':False,'owner_reader_exists':c.execute("SELECT to_regnamespace('bri_iam_owner') IS NOT NULL").fetchone()[0]}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_subparsers(dest='mode',required=True)
    modes.add_parser('package');modes.add_parser('inspect')
    install=modes.add_parser('install');install.add_argument('--approve-install',action='store_true',required=True)
    execute=modes.add_parser('execute')
    execute.add_argument('--approve-bootstrap',action='store_true',required=True)
    execute.add_argument('--installation',type=UUID,required=True)
    execute.add_argument('--user',type=UUID,required=True);execute.add_argument('--email',required=True)
    args=parser.parse_args(argv)
    if os.environ.get('SSLKEYLOGFILE') or any(k.startswith('PG') for k in os.environ) or any(os.environ.get(k) for k in ('LD_PRELOAD','LD_AUDIT')):
        print('STOP: unsafe logging/connection/loader environment. No credentials loaded.');return 2
    if args.mode=='package':print(json.dumps(package(),indent=2));return 0
    try:
        values=environment()
        with connect(values,'MIGRATION_DATABASE_URL','postgres') as c:
            before=inspect(c)
            if args.mode=='inspect':print(json.dumps({'package':package(),'installation':before},indent=2));return 0
            if args.mode=='install':
                if before['installed'] or before['owner_reader_exists']:raise RuntimeError('Existing/partial install; reconcile without automatic retry')
                with c.transaction():
                    c.execute('SET TRANSACTION READ WRITE');c.execute("SET LOCAL statement_timeout='15s'")
                    c.execute((ROOT/'db/iam_changes'/FILES[0]).read_text(),prepare=False)
                with connect(values,'BRI_MIGRATION_ROLE_DATABASE_URL','bri_migrator') as migration,migration.transaction():
                    migration.execute('SET TRANSACTION READ WRITE');migration.execute("SET LOCAL statement_timeout='15s'")
                    flags=migration.execute('SELECT rolcanlogin,rolconnlimit,rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolinherit,rolreplication FROM pg_roles WHERE rolname=current_user').fetchone()
                    if flags!=(True,2,False,False,False,False,False,False):raise RuntimeError('Unexpected restricted migration role')
                    migration.execute("SELECT set_config('bri.iam_package_digest',%s,true)",(package()['sha256'],))
                    migration.execute((ROOT/'db/iam_changes'/FILES[1]).read_text(),prepare=False)
            else:
                if not before['installed'] or before['consumed_at'] is not None or before['installation_id']!=str(args.installation):raise RuntimeError('Bootstrap closed or wrong installation')
                with c.transaction():
                    c.execute('SET TRANSACTION READ WRITE');c.execute("SET LOCAL statement_timeout='15s'")
                    result=c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(args.installation,PROJECT,'development',args.user,args.email)).fetchone()[0]
                # Independent readback, not a second invocation.
                with connect(values,'MIGRATION_DATABASE_URL','postgres') as observer:
                    receipt=observer.execute('SELECT a.event_id::text,a.infrastructure_actor,a.provider_user_id::text,a.principal_id::text,s.status FROM bri.iam_bootstrap_audit a JOIN bri.platform_superadmins s USING(principal_id) WHERE a.installation_id=%s AND a.provider_user_id=%s',(args.installation,args.user)).fetchall()
                    if len(receipt)!=1 or receipt[0][1:]!=('postgres',str(args.user),str(result),'active'):raise RuntimeError('Bootstrap receipt not confirmed')
                    if observer.execute("SELECT has_function_privilege('postgres','bri.bootstrap_platform_admin(uuid,text,text,uuid,text)','EXECUTE')").fetchone()[0]:raise RuntimeError('Bootstrap authority not retired')
                    # Remove the now-unneeded exact provider-reader delegation.
                    with observer.transaction():
                        observer.execute('SET TRANSACTION READ WRITE')
                        observer.execute('REVOKE EXECUTE ON FUNCTION bri_iam_owner.iam_provider_identity_exists(uuid,text) FROM bri_migrator')
                    if observer.execute("SELECT has_function_privilege('bri_migrator','bri_iam_owner.iam_provider_identity_exists(uuid,text)','EXECUTE')").fetchone()[0]:raise RuntimeError('Reader delegation not retired')
                    print(json.dumps({'bootstrap':'committed-and-retired','receipt':receipt[0]},indent=2))
        with connect(values,'MIGRATION_DATABASE_URL','postgres') as observer:print(json.dumps({'installation':inspect(observer)},indent=2))
        return 0
    except Exception as exc:
        print('STOP: operation unavailable, failed or ambiguous ('+type(exc).__name__+'). No automatic retry; reconcile exact installation and audit before any further action. No private diagnostics emitted.')
        return 2

if __name__=='__main__':raise SystemExit(main())
