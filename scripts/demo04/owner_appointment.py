"""Supervised one-time appointment packet. No database or Management writes.

Only an Owner's subsequent private SQL/terminal actions can issue/execute a permit.
Management bearer and native token are read via hidden prompts, never arguments.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

import httpx

PROJECT = 'bwqdyibvuecgthtatrtv'
ISSUER = f'https://{PROJECT}.supabase.co/auth/v1'
USER = '0b7ebbdb-dadd-4ede-91df-4cc5243aac80'
EXECUTOR = 'bri_am7_platform_executor'


class Denied(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def management_owner(client, organization, expected_owner):
    """Use one provider-authenticated credential, never an email/DB-secret join.

    This is current provider identity/role verification, not proof of interactive
    reauthentication. The latter is a supervised Dashboard Owner action.
    """
    if not re.fullmatch(r'[\w-]{1,100}', organization, flags=re.ASCII) or not expected_owner:
        raise Denied('Invalid independently reviewed organization/Owner binding')
    def read(path):
        try:
            response = client.get('https://api.supabase.com' + path)
            if response.status_code != 200 or response.headers.get('link') or response.headers.get('content-range'):
                raise Denied('Management read incomplete or refused')
            return response.json()
        except (httpx.HTTPError, ValueError):
            raise Denied('Management read unavailable') from None
    profile = read('/v1/profile')
    if not isinstance(profile, dict) or profile.get('gotrue_id') != expected_owner:
        raise Denied('Authenticated Management principal is not the reviewed Owner')
    project = read('/v1/projects/' + PROJECT)
    if not isinstance(project, dict) or project.get('ref') != PROJECT or project.get('organization_slug') != organization:
        raise Denied('Project/organization mismatch')
    members = read('/v1/organizations/' + organization + '/members')
    if not isinstance(members, list) or not all(isinstance(m, dict) and isinstance(m.get('user_id'), str) for m in members):
        raise Denied('Malformed provider roster')
    if [m.get('role_name') for m in members if m['user_id'] == expected_owner] != ['Owner']:
        raise Denied('Exact current Owner role absent or ambiguous')
    return expected_owner


async def native_proof(token, publishable_key, *, client=None):
    from bri.api.authentication import SupabaseTokenVerifier
    verifier = SupabaseTokenVerifier(f'https://{PROJECT}.supabase.co', publishable_key, client=client)
    identity = await verifier.verify(token)
    _, claims = verifier._decode_claims(token)  # Only after live Auth accepted the exact bearer.
    now = time.time()
    password, totp = identity.primary_authenticated_at, identity.totp_authenticated_at
    if (identity.auth_user_id != USER or type(password) is not int or type(totp) is not int
            or not now - 900 < password <= totp <= now or type(claims['exp']) is not int):
        raise Denied('Exact designated native account with fresh password and TOTP required')
    return {'issuer': identity.issuer, 'user': identity.auth_user_id, 'session': identity.session_id,
            'password': password, 'totp': totp, 'expires': claims['exp'],
            'token_sha256': sha256(token.encode('ascii')).hexdigest()}


# Exact accepted 0001–0029 + 0044–0047 ledger, not the held AM15 branch.
ROLLOUT = '4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133'


def digest(value):
    return sha256(canonical(value).encode('ascii')).hexdigest()


def make_request(proof, organization, owner):
    now = int(time.time())
    expires = min(now + 120, proof['expires'], proof['password'] + 899)
    if (proof['issuer'] != ISSUER or proof['user'] != USER or not now < expires
            or not now - 900 < proof['password'] <= proof['totp'] <= now):
        raise Denied('Native evidence unavailable or expired')
    infrastructure = {'project': PROJECT, 'database': 'postgres', 'executor': EXECUTOR,
                      'organization': organization, 'issuer': ISSUER}
    return {'version': 'demo04-supervised-owner-v1', 'request_id': str(uuid4()), 'owner': owner,
            'organization': organization, 'management_challenge': os.urandom(32).hex(),
            'project': PROJECT, 'database': 'postgres', 'executor': EXECUTOR,
            'payload': {'operation': 'appoint', 'platform': proof},
            'infrastructure_sha256': digest(infrastructure), 'rollout_sha256': ROLLOUT,
            'not_before': now, 'expires': expires}


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def packet(request, consent):
    if 'custody' in request or request.get('version') == 'demo06-supervised-split-custody-v1':
        from scripts.demo06.appointment_custody import packet as split_packet
        return split_packet(request, consent)
    return _legacy_packet(request, consent)


def _legacy_packet(request, consent):
    """Produce commands only; the human Owner is the supervised trust boundary.

    This is not a signed fixture attestation or an autonomous consent verifier.
    Existing AM7 is the only persistent operation/permit mechanism used.
    """
    if consent != 'approve first platform appointment ' + digest(request):
        raise Denied('Exact affirmative Owner consent required')
    if not request['not_before'] <= time.time() < request['expires']:
        raise Denied('Owner approval window expired')
    approval = {'request': request, 'intent': consent, 'approved_at': int(time.time()),
                'ceremony': 'supervised private Owner Dashboard + terminal; not machine-attested reauthentication'}
    rid = literal(request['request_id']) + '::uuid'
    payload = literal(canonical(request['payload'])) + '::jsonb'
    expiry = request['expires']
    owner_hash, infra_hash = digest(approval), request['infrastructure_sha256']
    rollout_hash = request['rollout_sha256']
    base = "BEGIN ISOLATION LEVEL READ COMMITTED;\nSET LOCAL statement_timeout='10s';\nSET LOCAL lock_timeout='5s';\n"
    fence = 'SELECT bri.lock_user_provisioning_governance();\n'
    # No grants are performed by this Python process. These are explicit future
    # Owner actions, separately displayed/reviewed, not migration provisioning.
    permit = base + fence + f"""DO $owner$
BEGIN
 IF current_database() <> 'postgres' OR session_user <> 'postgres'
    OR clock_timestamp() >= to_timestamp({expiry})
    OR NOT bri.am7_prefix_matches(true)
    OR (SELECT encode(sha256(convert_to(string_agg(version||':'||checksum,E'\\n' ORDER BY version COLLATE "C"),'UTF8')),'hex')
        FROM bri.schema_migrations) IS DISTINCT FROM '{ROLLOUT}'
    OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{EXECUTOR}' AND rolcanlogin AND rolconnlimit=1
        AND NOT (rolinherit OR rolsuper OR rolreplication OR rolcreatedb OR rolcreaterole OR rolbypassrls))
    OR EXISTS (SELECT FROM bri.am7_permit)
    OR EXISTS (SELECT FROM bri.am7_consumed WHERE operation='appoint')
    OR EXISTS (SELECT FROM bri.platform_superadmins)
 THEN RAISE EXCEPTION 'Owner appointment preflight refused'; END IF;
END $owner$;
-- Owner has privately verified Management identity and current Owner role,
-- reauthenticated in Dashboard, and explicitly approved the exact request hash.
-- No email-to-role join or database credential establishes this authority.
GRANT USAGE ON SCHEMA bri TO {EXECUTOR};
GRANT EXECUTE ON FUNCTION bri.am7_execute(uuid,jsonb) TO {EXECUTOR};
INSERT INTO bri.am7_permit(singleton,request_id,executor,payload,owner_approval,infrastructure_proof,rollout_proof,expires_at)
SELECT true,{rid},oid,{payload},decode('{owner_hash}','hex'),decode('{infra_hash}','hex'),
 decode('{rollout_hash}','hex'),to_timestamp({expiry}) FROM pg_roles WHERE rolname='{EXECUTOR}';
DO $check$ BEGIN
 IF (SELECT count(*) FROM bri.am7_permit WHERE request_id={rid}) <> 1
 THEN RAISE EXCEPTION 'Dedicated executor unavailable'; END IF;
END $check$;
COMMIT;
SELECT request_id,expires_at FROM bri.am7_permit WHERE request_id={rid};
"""
    execute = base + f"""DO $executor$ BEGIN
 IF session_user <> '{EXECUTOR}' OR current_user <> '{EXECUTOR}'
 THEN RAISE EXCEPTION 'Dedicated executor login required; SET ROLE is not sufficient'; END IF;
END $executor$;
SELECT bri.am7_execute({rid},{payload});
COMMIT;
"""
    retire = f"""REVOKE ALL ON FUNCTION bri.am7_execute(uuid,jsonb) FROM {EXECUTOR} CASCADE;
REVOKE ALL ON SCHEMA bri FROM {EXECUTOR} CASCADE;
ALTER ROLE {EXECUTOR} NOLOGIN;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='{EXECUTOR}' AND pid <> pg_backend_pid();
"""
    verify_retired = f"""DO $retired$ BEGIN
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='{EXECUTOR}' AND rolcanlogin)
    OR EXISTS (SELECT FROM pg_stat_activity WHERE usename='{EXECUTOR}')
    OR has_schema_privilege('{EXECUTOR}','bri','USAGE')
    OR has_function_privilege('{EXECUTOR}','bri.am7_execute(uuid,jsonb)','EXECUTE')
 THEN RAISE EXCEPTION 'Executor retirement incomplete'; END IF;
END $retired$;
"""
    reconcile = base + fence + f"""DO $receipt$ BEGIN
 IF NOT EXISTS (
 SELECT FROM bri.am7_consumed c JOIN bri.security_audit_events a ON a.event_id=c.audit_id
 JOIN bri.auth_identity_links i ON i.principal_id=a.subject_principal_id
 JOIN bri.auth_principals p ON p.principal_id=i.principal_id
 JOIN bri.platform_superadmins s ON s.principal_id=p.principal_id
 WHERE c.request_id={rid} AND c.operation='appoint' AND a.request_id=c.request_id
 AND a.event_type='platform.am7.appoint' AND a.outcome='success'
 AND c.owner_approval=decode('{owner_hash}','hex')
 AND c.infrastructure_proof=decode('{infra_hash}','hex') AND c.rollout_proof=decode('{rollout_hash}','hex')
 AND i.auth_user_id='{USER}' AND i.auth_issuer='{ISSUER}' AND i.auth_subject='{USER}'
 AND i.provider_type='native' AND i.status='active' AND p.status='active'
 AND p.deletion_requested_at IS NULL AND s.status='active'
 AND NOT EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.principal_id=p.principal_id)
 AND NOT EXISTS (SELECT FROM bri.auth_role_assignments r WHERE r.principal_id=p.principal_id))
 OR EXISTS (SELECT FROM bri.am7_permit WHERE request_id={rid})
 THEN RAISE EXCEPTION 'No exact committed appointment receipt; do not retry'; END IF;
END $receipt$;
""" + retire + 'COMMIT;\n' + verify_retired + f"SELECT request_id,audit_id FROM bri.am7_consumed WHERE request_id={rid};\n"
    cancel = base + fence + f"""DO $cancel$ BEGIN
 IF EXISTS (SELECT FROM bri.am7_consumed WHERE request_id={rid})
 THEN RAISE EXCEPTION 'Appointment committed: reconcile, never cancel or retry'; END IF;
 IF EXISTS (SELECT FROM bri.am7_permit WHERE request_id <> {rid})
 THEN RAISE EXCEPTION 'Another permit is present; stop'; END IF;
END $cancel$;
DELETE FROM bri.am7_permit WHERE request_id={rid} AND payload={payload}
 AND owner_approval=decode('{owner_hash}','hex');
""" + retire + 'COMMIT;\n' + verify_retired + f"""DO $absent$ BEGIN
 IF EXISTS (SELECT FROM bri.am7_permit WHERE request_id={rid})
 THEN RAISE EXCEPTION 'Permit cancellation incomplete'; END IF;
END $absent$;
"""
    return {'request.json': canonical(approval) + '\n', 'owner-permit.sql': permit,
            'execute.sql': execute, 'reconcile.sql': reconcile, 'cancel.sql': cancel}


def write_packet(directory, files):
    directory.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name, value in files.items():
        fd = os.open(directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())


def main(argv=None):
    if os.environ.get('SSLKEYLOGFILE'):
        raise Denied('TLS key logging is not permitted')
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare', help='Read-only verification; emit private SQL for Owner review')
    prepare.add_argument('--organization', required=True, help='Exact organization slug from authenticated Dashboard')
    prepare.add_argument('--owner', required=True, help='Exact Management ID, or manually observed Dashboard account identifier')
    prepare.add_argument('--custody', choices=('legacy-owner', 'restricted-migrator'), default='legacy-owner',
                         help='Explicit qualified SQL custody route; does not authorize or execute writes')
    prepare.add_argument('--out', required=True, type=Path, help='New directory below an existing private parent')
    verify = commands.add_parser('verify', help='Live native bearer recheck immediately before executor action; no DB writes')
    verify.add_argument('--packet', required=True, type=Path)
    args = parser.parse_args(argv)
    logging.disable(sys.maxsize)

    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Denied('Private interactive terminal required; never pipe credentials')
    key = getpass.getpass('Project publishable key (hidden; not an admin secret): ')
    token = getpass.getpass('Fresh native AAL2 access token, private clipboard only (hidden): ')
    proof = asyncio.run(native_proof(token, key))
    if args.command == 'verify':
        approval = json.loads((args.packet / 'request.json').read_text())
        request = approval['request']
        if proof != request['payload']['platform'] or not time.time() < request['expires']:
            raise Denied('Exact original token/session/request unavailable or expired; cancel unused permit')
        expected = packet(request, approval['intent'])
        # request.json approval timestamp differs, but SQL digests must match the
        # recorded immutable approval, not a new approval generated by verify.
        for name in ('execute.sql',):
            if (args.packet / name).read_text() != expected[name]:
                raise Denied('Executor SQL does not match the approved request')
        print('PASS current native bearer, exact issuer/sub/SID/password/TOTP/expiry/token binding. No database write.')
        return 0
    bearer = getpass.getpass('Existing Management bearer if available; blank uses supervised Dashboard observation (hidden): ')
    if bearer:
        with httpx.Client(headers={'Authorization': 'Bearer ' + bearer}, timeout=8,
                          follow_redirects=False, trust_env=False) as client:
            management_owner(client, args.organization, args.owner)
        provenance = 'provider-read profile/project/Owner-roster plus supervised authenticated Dashboard'
    else:
        provenance = 'manual: Owner/operator observed authenticated Dashboard account, exact project organization and current Owner row; not machine attestation'
    print('In the PRIVATE Dashboard, reauthenticate using the existing account/MFA; do not create or alter credentials.')
    print('Verify the signed-in account and its current Owner row for this exact project organization.')
    if input('Type exactly "Dashboard Owner observed now" after the supervised check: ') != 'Dashboard Owner observed now':
        raise Denied('Owner Dashboard ceremony cancelled')
    # Native verification is repeated after the human observation, before the challenge.
    proof = asyncio.run(native_proof(token, key))
    request = make_request(proof, args.organization, args.owner)
    if args.custody == 'restricted-migrator':
        from scripts.demo06.appointment_custody import bind_request
        request = bind_request(request)
    request['owner_verification'] = provenance
    request['dashboard_observed_at'] = int(time.time())
    print(canonical(request))
    print('This appoints the designated native account once; no tenant access, password or factor change.')
    confirmation = 'approve first platform appointment ' + digest(request)
    consent = input('Owner: type exactly ' + confirmation + '\n> ')
    if bearer:
        with httpx.Client(headers={'Authorization': 'Bearer ' + bearer}, timeout=8,
                          follow_redirects=False, trust_env=False) as client:
            management_owner(client, args.organization, args.owner)
    # Do not silently substitute refreshed/replaced token evidence after consent.
    if asyncio.run(native_proof(token, key)) != proof:
        raise Denied('Native evidence changed after Owner consent')
    write_packet(args.out, packet(request, consent))
    print('Prepared private packet only. No permit, grant, login, appointment or hosted write occurred.')
    if request.get('custody'):
        print('Owner-approved custodian applies custodian-permit.sql; verify exact bearer and execute only with dedicated login.')
        print('ALWAYS apply owner-disable.sql, then owner-observe.sql; custodian-retire.sql and owner-final.sql confirm completion.')
        print('For an unconsumed request only: custodian-cancel.sql then owner-cancel-final.sql; never retry uncertain execution.')
    else:
        print('Owner must review/apply owner-permit.sql, verify exact bearer, execute with dedicated login, then reconcile/retire.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (Exception, KeyboardInterrupt) as exc:
        # HTTP/DB/library errors may contain private request details: never echo them.
        print('STOP: private Owner procedure did not complete (' + type(exc).__name__ + '). No automatic retry.', file=sys.stderr)
        raise SystemExit(2)
