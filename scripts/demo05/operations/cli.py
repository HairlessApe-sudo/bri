"""CLI glue; hidden live proofs only, no automatic permit execution or mail."""
import argparse
import asyncio
import getpass
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from scripts.demo04 import owner_appointment
from .rollout import ROOT, PROJECT, build_plan, canonical, digest, ledger_digest, verify_plan_sources
from .execution import private_file, rollout_sql, run_private, service_environment, pg_environment
from . import customers, recovery


def load(path):
    return json.loads(path.read_text())


def read_plan(args):
    manifest = load(ROOT/'architecture/demo04-migration-manifest.json')
    extension = load(args.extension) if args.extension else None
    plan = build_plan(manifest,load(args.ledger),extension)
    verify_plan_sources(manifest,args.reference_root,extension)
    return plan


def rollout_approval(plan, binding, sql):
    return digest(dict(project=PROJECT,plan_sha256=plan['plan_sha256'],backup=binding['backup'],
                       recovery=binding['recovery'],sql_sha256=sha256(sql.encode()).hexdigest()))


def interactive():
    if os.getenv('SSLKEYLOGFILE') or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError('Private interactive terminal without TLS logging required')
    logging.disable(sys.maxsize)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('plan','prepare-rollout'):
        p = sub.add_parser(name)
        p.add_argument('--ledger',type=Path,required=True)
        p.add_argument('--reference-root',type=Path,required=True)
        p.add_argument('--extension',type=Path)
        if name == 'prepare-rollout':
            p.add_argument('--backup',type=Path,required=True)
            p.add_argument('--out',type=Path,required=True)
    p = sub.add_parser('apply')
    p.add_argument('--packet',type=Path,required=True)
    p.add_argument('--reference-root',type=Path,required=True)
    p.add_argument('--service-file',type=Path,required=True)
    p.add_argument('--service',required=True)
    p.add_argument('--pg-bin',type=Path,required=True)
    p = sub.add_parser('backup')
    p.add_argument('--service-file',type=Path,required=True)
    p.add_argument('--service',required=True)
    p.add_argument('--pg-bin',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p = sub.add_parser('rehearse-recovery')
    p.add_argument('--backup',type=Path,required=True)
    p.add_argument('--pg-bin',type=Path,required=True)
    p = sub.add_parser('customer-prepare')
    p.add_argument('--organization',required=True)
    p.add_argument('--owner',required=True)
    p.add_argument('--ledger',type=Path,required=True)
    p.add_argument('--reference-root',type=Path,required=True)
    p.add_argument('--extension',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p = sub.add_parser('customer-verify')
    p.add_argument('--packet',type=Path,required=True)
    args = parser.parse_args(argv)
    if args.command == 'plan':
        print(json.dumps(read_plan(args),indent=2))
        return 0
    if args.command == 'backup':
        recovery.backup(args.service_file,args.service,args.out,args.pg_bin)
        print('PASS private bri-only application archive captured; no database mutation; provider project recovery is separate.')
        return 0
    if args.command == 'rehearse-recovery':
        recovery.rehearse(args.backup,args.pg_bin)
        print('PASS isolated bri application data/schema/ledger restore only; no provider/Auth/storage/ownership/ACL recovery qualification.')
        return 0
    if args.command == 'prepare-rollout':
        plan = read_plan(args)
        private_file(args.backup/'backup.json')
        private_file(args.backup/'recovery.json')
        private_file(args.backup/'backup.dump')
        backup, receipt = load(args.backup/'backup.json'),load(args.backup/'recovery.json')
        recovery.validate_archive_scope(backup,receipt)
        if (not backup.get('appointment') or set(backup['appointment']) != {'request_id','audit_id'}
                or backup['project_ref'] != PROJECT or backup['ledger'] != plan['before']
                or receipt['ledger'] != plan['before'] or receipt.get('isolated_restore') is not True
                or sha256((args.backup/'backup.dump').read_bytes()).hexdigest() != backup['dump_sha256']
                or receipt['backup_sha256'] != backup['dump_sha256']):
            raise ValueError('Matching backup/recovery prerequisite missing')
        sql = rollout_sql(plan)
        owner_appointment.write_packet(args.out,{'plan.json':canonical(plan)+'\n','apply.sql':sql,
            'backup-binding.json':canonical(dict(backup=backup,recovery=receipt))+'\n'})
        print('Prepared exact rollout packet only; no approval or hosted write.')
        return 0
    if args.command == 'apply':
        interactive()
        env = pg_environment(args.pg_bin,service_environment(args.service_file,args.service,role='bri_migrator'))
        for name in ('plan.json','apply.sql','backup-binding.json'):
            private_file(args.packet/name)
        plan = load(args.packet/'plan.json')
        if plan.pop('plan_sha256') != digest(plan):
            raise ValueError('Plan drift')
        plan['plan_sha256'] = digest(plan)
        manifest = load(ROOT/'architecture/demo04-migration-manifest.json')
        fresh = build_plan(manifest,plan['before'],plan['extension'])
        verify_plan_sources(manifest,args.reference_root,plan['extension'])
        if fresh != plan or (args.packet/'apply.sql').read_text() != rollout_sql(plan):
            raise ValueError('SQL/manifest drift')
        binding = load(args.packet/'backup-binding.json')
        recovery.validate_archive_scope(binding['backup'],binding['recovery'])
        if (not binding['backup'].get('appointment') or set(binding['backup']['appointment']) != {'request_id','audit_id'}
                or binding['backup']['project_ref'] != PROJECT or binding['backup']['ledger'] != plan['before'] or binding['recovery']['ledger'] != plan['before'] or binding['recovery'].get('isolated_restore') is not True):
            raise ValueError('Backup binding mismatch')
        print(canonical(dict(project=PROJECT,plan_sha256=plan['plan_sha256'],pending=plan['pending'],backup_sha256=binding['backup']['dump_sha256'])))
        print('Refresh actual authenticated Dashboard Owner observation for this project. This is manual, not machine attestation.')
        print('This archive recovers bri only. Owner must separately verify provider full-project backup/recovery readiness before approving schema.')
        intent = 'approve schema rollout '+rollout_approval(plan,binding,(args.packet/'apply.sql').read_text())
        if input('Owner type exactly '+intent+'\n> ') != intent:
            raise ValueError('Owner schema consent absent')
        run_private([str(args.pg_bin/'psql'),'-X','-v','ON_ERROR_STOP=1','-f',str(args.packet/'apply.sql')],env)
        # Independent post-commit exact target readback, not a subprocess exit-code assertion.
        from .execution import ledger_assert
        result = subprocess.run([str(args.pg_bin/'psql'),'-X','-v','ON_ERROR_STOP=1','-c',ledger_assert(plan['after'])],env={**env,'PGOPTIONS':'-c default_transaction_read_only=on'},capture_output=True,check=False)
        if result.returncode:
            raise ValueError('Independent committed postflight failed')
        print('PASS exact committed ledger postflight. Runtime/worker/storage/mail gates unchanged.')
        return 0
    interactive()
    key = getpass.getpass('Project publishable key (hidden): ')
    tokens = [getpass.getpass('Prepared platform fresh AAL2 access token (hidden): ')]
    tokens += [getpass.getpass(e+' fresh AAL2 access token (hidden): ') for e in customers.EMAILS]
    async def proofs():
        return [await owner_appointment.native_proof(tokens[0],key)] + [await customers.customer_proof(t,key,e) for t,e in zip(tokens[1:],customers.EMAILS)]
    verified = asyncio.run(proofs())
    if args.command == 'customer-verify':
        approval = load(args.packet/'request.json')
        request = approval['request']
        if verified != [request['payload']['platform']]+request['payload']['customers']:
            raise ValueError('Original native proof changed')
        expected = customers.packet(request,approval['intent'])
        if (args.packet/'execute.sql').read_text() != expected['execute.sql']:
            raise ValueError('Original executor SQL changed')
        print('PASS exact original three live native proofs; no database mutation.')
        return 0
    plan = read_plan(args)
    if plan['pending']:
        raise ValueError('Exact reviewed rollout must be complete before this onboarding packet')
    print('Owner: privately reauthenticate existing Management account in Dashboard; observe signed-in identity, current accepted Owner row and exact project organization. Same human is allowed.')
    if input('Type exactly "Dashboard Owner observed now": ') != 'Dashboard Owner observed now':
        raise ValueError('Dashboard ceremony cancelled')
    if input('After real mailbox qualification/operator authorization, type exactly "both intended mailboxes qualified; no mail requested": ') != 'both intended mailboxes qualified; no mail requested':
        raise ValueError('Real mailbox qualification pending')
    verified = asyncio.run(proofs())
    request = customers.make_request(verified,args.organization,args.owner,ledger_digest(plan['after']))
    print(canonical(request))
    intent = 'approve Noordlicht native onboarding '+digest(request)
    consent = input('Owner type exactly '+intent+'\n> ')
    if asyncio.run(proofs()) != verified:
        raise ValueError('Native proof changed after consent')
    owner_appointment.write_packet(args.out,customers.packet(request,consent))
    print('Prepared private Noordlicht packet only. No permit, mail, role provisioning or account mutation.')
    return 0
