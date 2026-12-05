"""One-use Noordlicht packet on existing 0044; never invites or sends mail."""
import time
from uuid import UUID, uuid4
from hashlib import sha256
import httpx
from bri.api.authentication import SupabaseTokenVerifier
from scripts.demo04.owner_appointment import PROJECT, ISSUER, USER, literal
from .rollout import canonical, digest

EMAILS = ('blackravenstudios@outlook.com','ray.fluffy@outlook.com')
EXECUTOR = 'bri_am7_noordlicht_executor'


async def customer_proof(token, key, email, *, client=None):
    if email not in EMAILS:
        raise ValueError('Exact intended mailbox required')
    if client is None:
        async with httpx.AsyncClient(timeout=8,follow_redirects=False,trust_env=False) as live:
            return await customer_proof(token,key,email,client=live)
    verifier = SupabaseTokenVerifier(f'https://{PROJECT}.supabase.co',key,client=client)
    identity = await verifier.verify(token)
    _, claims = verifier._decode_claims(token)
    response = await client.get(ISSUER+'/user',headers={'Authorization':'Bearer '+token,'apikey':key})
    if response.status_code != 200:
        raise ValueError('Native subject/mailbox binding unavailable')
    user = response.json()
    now = time.time()
    password, totp = identity.primary_authenticated_at,identity.totp_authenticated_at
    if (user.get('id') != identity.auth_user_id or user.get('email') != email or not user.get('email_confirmed_at')
            or identity.auth_user_id == USER or identity.issuer != ISSUER
            or type(password) is not int or type(totp) is not int or type(claims['exp']) is not int
            or not now-900 < password <= totp <= now < claims['exp']):
        raise ValueError('Exact mailbox fresh native password/TOTP required')
    return dict(issuer=identity.issuer,user=identity.auth_user_id,session=identity.session_id,
                password=password,totp=totp,expires=claims['exp'],token_sha256=sha256(token.encode('ascii')).hexdigest())


def make_request(proofs, organization, owner, rollout):
    now = int(time.time())
    if len(proofs) != 3 or proofs[0]['user'] != USER or len({p['user'] for p in proofs}) != 3:
        raise ValueError('Designated platform and two distinct native customer accounts required')
    for p in proofs:
        if set(p) != {'issuer','user','session','password','totp','expires','token_sha256'} or p['issuer'] != ISSUER:
            raise ValueError('Exact native proof shape')
        if not UUID(p['user']).int or not UUID(p['session']).int or not now-900 < p['password'] <= p['totp'] <= now < p['expires']:
            raise ValueError('Native freshness')
    return dict(version='demo05-supervised-noordlicht-v1',request_id=str(uuid4()),project=PROJECT,database='postgres',
                executor=EXECUTOR,organization=organization,owner=owner,challenge=uuid4().hex,
                owner_verification='manual authenticated Dashboard observation, not machine attestation',
                mailbox_bindings=[dict(email=e,user=p['user']) for e,p in zip(EMAILS,proofs[1:])],
                payload=dict(operation='onboard',tenant='tenant-synth-noordlicht',platform=proofs[0],customers=proofs[1:]),
                rollout_sha256=rollout,not_before=now,expires=min(now+120,*[min(p['expires'],p['password']+899) for p in proofs]))


def packet(request, consent):
    if consent != 'approve Noordlicht native onboarding '+digest(request) or not request['not_before'] <= time.time() < request['expires']:
        raise ValueError('Fresh request-bound Owner consent required')
    approval = dict(request=request,intent=consent,approved_at=int(time.time()))
    rid = literal(request['request_id'])+'::uuid'
    payload = literal(canonical(request['payload']))+'::jsonb'
    hashes = [digest(approval),digest({k:request[k] for k in ('project','database','organization','executor')}),request['rollout_sha256']]
    if any(len(h)!=64 or any(c not in '0123456789abcdef' for c in h) for h in hashes):
        raise ValueError('Invalid bound digests')
    start = "BEGIN ISOLATION LEVEL READ COMMITTED;\nSET LOCAL statement_timeout='10s';\nSET LOCAL lock_timeout='5s';\nSELECT bri.lock_user_provisioning_governance();\n"
    retire = f"REVOKE ALL ON FUNCTION bri.am7_execute(uuid,jsonb) FROM {EXECUTOR} CASCADE;\nREVOKE ALL ON SCHEMA bri FROM {EXECUTOR} CASCADE;\nALTER ROLE {EXECUTOR} NOLOGIN;\nSELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='{EXECUTOR}' AND pid<>pg_backend_pid();\n"
    retired = f"""DO $retired$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='{EXECUTOR}' AND rolcanlogin)
 OR EXISTS(SELECT FROM pg_stat_activity WHERE usename='{EXECUTOR}')
 OR has_schema_privilege('{EXECUTOR}','bri','USAGE') OR has_function_privilege('{EXECUTOR}','bri.am7_execute(uuid,jsonb)','EXECUTE')
 THEN RAISE EXCEPTION 'Noordlicht executor retirement failed'; END IF; END $retired$;\n"""
    permit = start+f"""DO $owner$ BEGIN
 IF session_user <> 'postgres' OR current_database()<>'postgres' OR clock_timestamp()>=to_timestamp({request['expires']})
 OR NOT bri.am7_prefix_matches(true)
 OR (SELECT encode(sha256(convert_to(string_agg(version||':'||checksum,E'\\n' ORDER BY version COLLATE "C"),'UTF8')),'hex') FROM bri.schema_migrations) IS DISTINCT FROM '{hashes[2]}'
 OR EXISTS(SELECT FROM bri.am7_permit) OR EXISTS(SELECT FROM bri.client_activation WHERE tenant_id='tenant-synth-noordlicht')
 OR NOT EXISTS(SELECT FROM pg_roles WHERE rolname='{EXECUTOR}' AND rolcanlogin AND rolconnlimit=1 AND NOT(rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
 THEN RAISE EXCEPTION 'Noordlicht Owner preflight refused'; END IF;
END $owner$;
"""
    permit += f"""GRANT USAGE ON SCHEMA bri TO {EXECUTOR};
GRANT EXECUTE ON FUNCTION bri.am7_execute(uuid,jsonb) TO {EXECUTOR};
INSERT INTO bri.am7_permit(singleton,request_id,executor,payload,owner_approval,infrastructure_proof,rollout_proof,expires_at)
SELECT true,{rid},oid,{payload},decode('{hashes[0]}','hex'),decode('{hashes[1]}','hex'),decode('{hashes[2]}','hex'),to_timestamp({request['expires']}) FROM pg_roles WHERE rolname='{EXECUTOR}';
COMMIT;
SELECT request_id,expires_at FROM bri.am7_permit WHERE request_id={rid};
"""
    execute = start.replace('SELECT bri.lock_user_provisioning_governance();\n','')+f"""DO $login$ BEGIN IF session_user<>'{EXECUTOR}' OR current_user<>'{EXECUTOR}' THEN RAISE EXCEPTION 'Dedicated login required'; END IF; END $login$;
SELECT bri.am7_execute({rid},{payload});
COMMIT;
"""
    customers = ','.join(literal(p['user'])+'::uuid' for p in request['payload']['customers'])
    reconcile = start+f"""DO $receipt$ BEGIN
 IF NOT EXISTS(SELECT FROM bri.am7_consumed c JOIN bri.security_audit_events a ON a.event_id=c.audit_id
 WHERE c.request_id={rid} AND c.operation='onboard' AND a.request_id=c.request_id AND a.event_type='platform.am7.onboard' AND a.outcome='success'
 AND c.owner_approval=decode('{hashes[0]}','hex') AND c.infrastructure_proof=decode('{hashes[1]}','hex') AND c.rollout_proof=decode('{hashes[2]}','hex'))
 OR EXISTS(SELECT FROM bri.am7_permit WHERE request_id={rid})
 OR NOT EXISTS(SELECT FROM bri.client_activation WHERE tenant_id='tenant-synth-noordlicht')
 OR (SELECT count(*) FROM bri.auth_identity_links i JOIN bri.auth_tenant_memberships m USING(principal_id)
 WHERE i.auth_user_id IN ({customers}) AND i.auth_issuer='{ISSUER}' AND i.provider_type='native' AND i.status='active'
 AND m.tenant_id='tenant-synth-noordlicht' AND m.membership_type='admin' AND m.emergency_admin AND m.status='active'
 AND EXISTS(SELECT FROM bri.governance_eligible g WHERE g.tenant_id=m.tenant_id AND g.principal_id=m.principal_id)) <> 2
 OR EXISTS(SELECT FROM bri.auth_identity_links i JOIN bri.auth_tenant_memberships m USING(principal_id) WHERE i.auth_user_id='{USER}')
 OR EXISTS(SELECT FROM bri.auth_identity_links i JOIN bri.auth_role_assignments r USING(principal_id) WHERE i.auth_user_id='{USER}')
 THEN RAISE EXCEPTION 'No exact committed onboarding receipt; never retry'; END IF;
END $receipt$;
"""+retire+'COMMIT;\n'+retired+f'SELECT request_id,audit_id FROM bri.am7_consumed WHERE request_id={rid};\n'
    cancel = start+f"""DO $cancel$ BEGIN IF EXISTS(SELECT FROM bri.am7_consumed WHERE request_id={rid}) OR EXISTS(SELECT FROM bri.am7_permit WHERE request_id<>{rid}) THEN RAISE EXCEPTION 'Reconcile committed/other request'; END IF; END $cancel$;
DELETE FROM bri.am7_permit WHERE request_id={rid} AND payload={payload} AND owner_approval=decode('{hashes[0]}','hex');
"""+retire+'COMMIT;\n'+retired+f"DO $absent$ BEGIN IF EXISTS(SELECT FROM bri.am7_permit WHERE request_id={rid}) THEN RAISE EXCEPTION 'Permit remains'; END IF; END $absent$;\n"
    return {'request.json':canonical(approval)+'\n','owner-permit.sql':permit,'execute.sql':execute,'reconcile.sql':reconcile,'cancel.sql':cancel}
