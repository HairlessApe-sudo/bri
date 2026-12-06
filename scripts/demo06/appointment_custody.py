"""Split existing AM7 packet custody, without changing SQL routines or privileges.

Generation only: actual Owner consent/native proof are collected by the existing
prepare CLI. No DB connection or privileged execution is performed here.
"""
import json
from scripts.demo04 import owner_appointment as old

CUSTODY={'permit_issuer':'bri_migrator','observer':'postgres','role_administrator':'postgres','executor':old.EXECUTOR}
VERSION='demo06-supervised-split-custody-v1'
BASE="BEGIN ISOLATION LEVEL READ COMMITTED;\nSET LOCAL statement_timeout='10s';\nSET LOCAL lock_timeout='5s';\n"
READ="BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSET LOCAL statement_timeout='10s';\n"
FENCE='SELECT bri.lock_user_provisioning_governance();\n'


def infrastructure(request):
    return dict(project=old.PROJECT,database='postgres',executor=old.EXECUTOR,
                organization=request['organization'],issuer=old.ISSUER,custody=CUSTODY)


def bind_request(request):
    result=dict(request,version=VERSION,custody=dict(CUSTODY))
    result['infrastructure_sha256']=old.digest(infrastructure(result))
    return result


def section(sql,start,end):
    if sql.count(start)!=1 or sql.count(end)!=1:
        raise old.Denied('Accepted packet source structure changed; requalification required')
    return start+sql.split(start,1)[1].split(end,1)[0]+end+'\n'


def replace_once(sql,before,after):
    if sql.count(before)!=1:raise old.Denied('Accepted packet source structure changed')
    return sql.replace(before,after,1)


def packet(request,consent):
    if (request.get('version')!=VERSION or request.get('custody')!=CUSTODY
        or request.get('project')!=old.PROJECT or request.get('database')!='postgres'
        or request.get('executor')!=old.EXECUTOR or request.get('rollout_sha256')!=old.ROLLOUT
        or request.get('payload',{}).get('operation')!='appoint'
        or request.get('payload',{}).get('platform',{}).get('user')!=old.USER
        or request.get('payload',{}).get('platform',{}).get('issuer')!=old.ISSUER
        or request.get('infrastructure_sha256')!=old.digest(infrastructure(request))):
        raise old.Denied('Exact split-custody request binding required')
    original=old._legacy_packet(request,consent)
    approval=json.loads(original['request.json'])
    rid=old.literal(request['request_id'])+'::uuid'
    owner_hash=old.digest(approval);infra=request['infrastructure_sha256'];rollout=request['rollout_sha256']
    custodian="""DO $custodian$ BEGIN
 IF current_database()<>'postgres' OR session_user <> 'bri_migrator' OR current_user<>'bri_migrator'
 OR current_setting('role') NOT IN ('none','bri_migrator') OR current_setting('transaction_isolation')<>'read committed'
 OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname='bri_migrator' AND rolcanlogin AND rolconnlimit=2
   AND NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication))
 OR EXISTS (SELECT FROM pg_auth_members a JOIN pg_roles r ON r.oid=a.roleid
   JOIN pg_roles m ON m.oid=a.member JOIN pg_roles g ON g.oid=a.grantor
   WHERE (a.member='bri_migrator'::regrole OR a.roleid='bri_migrator'::regrole)
   AND NOT (r.rolname='bri_migrator' AND m.rolname='postgres' AND g.rolname='supabase_admin'
     AND a.admin_option AND NOT a.inherit_option AND NOT a.set_option))
 THEN RAISE EXCEPTION 'Actual restricted custodian login required' USING ERRCODE='42501'; END IF;
END $custodian$;
"""
    observer="""DO $observer$ BEGIN
 IF current_database()<>'postgres' OR session_user<>'postgres' OR current_user<>'postgres'
 OR current_setting('role') NOT IN ('none','postgres')
 THEN RAISE EXCEPTION 'Actual authorized Owner observer/role administrator required' USING ERRCODE='42501'; END IF;
END $observer$;
"""
    prefix=BASE+FENCE
    if not original['owner-permit.sql'].startswith(prefix):raise old.Denied('Accepted permit prefix changed')
    permit=replace_once(original['owner-permit.sql'],prefix,BASE+custodian+FENCE)
    permit=replace_once(permit,"session_user <> 'postgres'","session_user <> 'bri_migrator' OR current_user <> 'bri_migrator'")
    receipt=section(original['reconcile.sql'],'DO $receipt$','END $receipt$;')
    retired=section(original['reconcile.sql'],'DO $retired$','END $retired$;')
    revoke=(f'REVOKE ALL ON FUNCTION bri.am7_execute(uuid,jsonb) FROM {old.EXECUTOR} CASCADE;\n'
            f'REVOKE ALL ON SCHEMA bri FROM {old.EXECUTOR} CASCADE;\n')
    consumed=f"""DO $consumed$ BEGIN
 IF NOT EXISTS (SELECT FROM bri.am7_consumed WHERE request_id={rid} AND operation='appoint' AND audit_id IS NOT NULL
   AND owner_approval=decode('{owner_hash}','hex') AND infrastructure_proof=decode('{infra}','hex')
   AND rollout_proof=decode('{rollout}','hex')) OR EXISTS (SELECT FROM bri.am7_permit)
 THEN RAISE EXCEPTION 'Exact committed consumption required; independent Owner audit observation remains mandatory'; END IF;
END $consumed$;
"""
    read_receipt=f'SELECT request_id,audit_id FROM bri.am7_consumed WHERE request_id={rid};\n'
    cancel=original['cancel.sql']
    if not cancel.startswith(prefix) or cancel.count(revoke)!=1:raise old.Denied('Accepted cancel structure changed')
    cancel_body=cancel[len(prefix):].split(revoke,1)[0]
    no_permit=f"""DO $unused$ BEGIN
 IF EXISTS (SELECT FROM bri.am7_consumed WHERE request_id={rid}) OR EXISTS (SELECT FROM bri.am7_permit)
 THEN RAISE EXCEPTION 'Unused request retirement not reconciled'; END IF;
END $unused$;
"""
    disable=f"""ALTER ROLE {old.EXECUTOR} NOLOGIN;
SELECT pg_terminate_backend(pid,5000) FROM pg_stat_activity WHERE usename='{old.EXECUTOR}' AND pid<>pg_backend_pid();
SELECT pg_stat_clear_snapshot();
DO $disabled$ BEGIN
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='{old.EXECUTOR}' AND rolcanlogin)
 OR EXISTS (SELECT FROM pg_stat_activity WHERE usename='{old.EXECUTOR}')
 THEN RAISE EXCEPTION 'Temporary login not closed'; END IF;
END $disabled$;
"""
    return {
        'request.json':original['request.json'],
        'custodian-permit.sql':permit,
        'execute.sql':original['execute.sql'],
        # Observer reads immutable audit/identity through existing authorized
        # read rights; it neither invokes a write fence nor gains new privileges.
        'owner-observe.sql':READ+observer+receipt+read_receipt+'COMMIT;\n',
        # Custodian may be unable to see audit rows under FORCE RLS. Recheck
        # exact immutable consumption here; never widen audit policies.
        'custodian-retire.sql':BASE+custodian+FENCE+consumed+revoke+'COMMIT;\n',
        'custodian-cancel.sql':BASE+custodian+FENCE+cancel_body+no_permit+revoke+'COMMIT;\n',
        # Closing a temporary login is separate role administration, not a
        # substitute for fenced native permit/grant cleanup. Safe on failure.
        'owner-disable.sql':BASE+observer+disable+'COMMIT;\n',
        'owner-final.sql':READ+observer+receipt+retired+read_receipt+'COMMIT;\n',
        'owner-cancel-final.sql':READ+observer+no_permit+retired+'COMMIT;\n',
    }
