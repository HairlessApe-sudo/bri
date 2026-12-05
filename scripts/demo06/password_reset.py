#!/usr/bin/env python3
"""Private, exact-account administrative password reset. No appointment capability.

Reuses the frozen AM13 administrative provider and masked terminal UI. Live reset
requires the Owner's own unrecorded TTY. No password sign-in attempts are made.
"""
from __future__ import annotations
import argparse
import fcntl
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import resource
import secrets
import stat
import sys
import time
from uuid import uuid4

ROOT=Path('/home/black/.local/share/bri-demo-01')
PROJECT='bwqdyibvuecgthtatrtv'
USER='0b7ebbdb-dadd-4ede-91df-4cc5243aac80'
EMAIL='ray@blackravenstudios.nl'
STATE=Path.home()/'.local/state/bri-demo06-password-reset'
BASE=Path('/home/black/.hermes/evidence/BRI')
HELPERS={
 'provision':(BASE/'DEV-02-AM13.SFj6YY23/provision.py','1fae6073e3f31cf963f8257e809626c1f6e0027cb09bce71f3a631937bb5eb28'),
 'provider':(BASE/'DEV-02-AM11.tzKStzGT/qualify.py','7b7710f906844a93c8e8e26cab50a3f4736479be75e98ef45065e78feab5bb45'),
 'ui':(BASE/'DEV-02-AM13-prep/prepare.py','da03d877873915aab6d672867008b3be24db6173bdd7750c796ecb5b46246a23'),
}

class Stop(Exception):
    """Only fixed safe operator text is allowed here."""

def account_snapshot(u):
    if (not isinstance(u,dict) or u.get('id')!=USER or u.get('email')!=EMAIL
        or not isinstance(u.get('email_confirmed_at'),str) or not u['email_confirmed_at']
        or u.get('is_anonymous') is not False or u.get('banned_until') is not None):
        raise Stop('Exact confirmed, non-banned designated native account required; no reset.')
    factors=u.get('factors')
    if (not isinstance(factors,list) or len(factors)!=1 or not isinstance(factors[0],dict)
        or factors[0].get('factor_type')!='totp' or factors[0].get('status')!='verified'
        or not isinstance(factors[0].get('id'),str) or not factors[0]['id']):
        raise Stop('Exactly the existing verified TOTP must be present; no factor change permitted.')
    # Deliberately never retain the full provider response or factor secret data.
    return {k:u.get(k) for k in ('id','email','email_confirmed_at','confirmed_at')} | {
        'factor':{k:factors[0].get(k) for k in ('id','factor_type','status','created_at')}}

def check_database(s):
    expected=dict(project=PROJECT,database='postgres',owner='postgres',tls=True,
                  executor_retired=True,permits=0,appointments=0,native_links=0)
    if any(s.get(k)!=v for k,v in expected.items()):
        raise Stop('Pre-appointment scope or retired executor prerequisite changed; stop without workaround.')
    for key in ('sessions','refresh_tokens'):
        if type(s.get(key)) is not int or s[key]<0:raise Stop('Provider session readback unavailable.')
    return s

def write_private(path,value):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as stream:
        json.dump(value,stream,sort_keys=True,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
    directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(directory)
    finally:os.close(directory)

def reset(api,ui,state,read_database):
    if (state/'attempt.json').exists() or (state/'receipt.json').exists():
        raise Stop('An attempt/receipt already exists. Do not retry; use status and reconcile the existing operation.')
    before=account_snapshot(api('GET'));check_database(read_database())
    ui.say('Project: '+PROJECT+'; existing account: '+EMAIL+' / '+USER)
    ui.say('Only the password will change. Existing confirmation/TOTP stay unchanged. Provider reset revokes refreshable sessions.')
    ui.say('Use a unique password-manager-generated permanent password: 24–64 printable ASCII characters. No recording/logging.')
    password=ui.hidden('New permanent password (masked): ')
    confirmation=ui.hidden('Confirm new permanent password (masked): ')
    if not (24<=len(password)<=64 and all(32<=ord(c)<=126 for c in password)):
        raise Stop('Use 24–64 printable ASCII characters. No reset request was sent.')
    if not secrets.compare_digest(password,confirmation):
        raise Stop('Password entries did not match. No reset request was sent.')
    if ui.confirm('Type exactly RESET PASSWORD '+USER+'\n> ')!='RESET PASSWORD '+USER:
        raise Stop('Exact reset consent absent. No reset request was sent.')
    if account_snapshot(api('GET'))!=before:raise Stop('Account/factor changed before reset; no mutation.')
    latest=check_database(read_database())
    attempt=dict(operation_id=str(uuid4()),project=PROJECT,user=USER,email=EMAIL,
                 started_at=int(time.time()),before=before,provider_sessions_before=latest['sessions'],
                 unrevoked_refresh_tokens_before=latest['refresh_tokens'],operation='administrative-password-only-reset')
    # Durable nonsecret marker BEFORE the single external write. Never auto-retry.
    write_private(state/'attempt.json',attempt)
    acknowledged=api('PUT',{'password':password})
    password=confirmation=''  # Best effort only; Python cannot guarantee memory wiping.
    if account_snapshot(acknowledged)!=before:raise Stop('Reset may have committed; acknowledgement identity/factor mismatch. Do not retry.')
    if account_snapshot(api('GET'))!=before:raise Stop('Reset may have committed; independent identity/factor readback mismatch. Do not retry.')
    after=check_database(read_database())
    if after['sessions'] or after['refresh_tokens']:
        raise Stop('Password may be changed; provider refreshable-session revocation not confirmed. No SQL deletion or retry.')
    receipt=dict(attempt,completed_at=int(time.time()),provider_update_acknowledged=True,
                 independent_account_and_factor_readback=True,sessions_and_refreshability_cleared=True,
                 password_login_verified=False,totp_login_verified=False,
                 session_limit='Existing access JWTs may remain usable until expiry under the accepted development limitation.')
    write_private(state/'receipt.json',receipt)
    ui.say('PASS: password-only update acknowledged; exact account/confirmation/verified TOTP preserved; session readback clear.')
    ui.say('Password/TOTP sign-in is NOT yet verified. Do not rerun this reset. Use the actual BRI login page once.')
    return receipt

class AdminTransport:
    def __init__(self,frozen):self.frozen=frozen
    def __call__(self,method,body=None):
        if not ((method=='GET' and body is None) or
                (method=='PUT' and isinstance(body,dict) and set(body)=={'password'} and isinstance(body['password'],str))):
            raise Stop('Only exact-user GET or password-only PUT is permitted.')
        status,data,_=self.frozen.req('Exact-account '+('readback' if method=='GET' else 'password reset'),
                                    method,'/admin/users/'+USER,body,admin=True)
        if status!=200:
            code=data.get('code',data.get('error_code')) if isinstance(data,dict) else None
            safe=code if code in ('weak_password','same_password','validation_failed','over_request_rate_limit','bad_jwt','insufficient_aal') else 'unclassified'
            raise Stop('Provider refused exact-user operation: HTTP '+str(status)+' ('+safe+'). Do not automatically retry.')
        return data

def load_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    if spec is None or spec.loader is None:raise Stop('Established helper unavailable.')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def load_helpers():
    for path,expected in HELPERS.values():
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise Stop('Established operator helper checksum changed; stop before credential loading.')
    provision=load_module('am13_reset_provision',HELPERS['provision'][0])
    ui_module=load_module('am13_reset_ui',HELPERS['ui'][0])
    return AdminTransport(provision.provider()),ui_module

def database_state():
    # Read-only observation; the Auth API, never SQL, performs reset/revocation.
    sys.path[:0]=[str(ROOT),str(ROOT/'src')]
    from scripts.demo03_readonly_readiness import environment,connect
    with connect(environment(),'MIGRATION_DATABASE_URL','postgres') as c:
        with c.transaction():
            c.execute('SET TRANSACTION READ ONLY');c.execute("SET LOCAL statement_timeout='5s'")
            db,owner,current=c.execute('SELECT current_database(),session_user,current_user').fetchone()
            if owner!=current:raise Stop('Actual Owner observer login required; SET ROLE is not sufficient.')
            role=c.execute("SELECT rolcanlogin,has_schema_privilege(oid,'bri','USAGE'),has_function_privilege(oid,'bri.am7_execute(uuid,jsonb)','EXECUTE'),(SELECT count(*) FROM pg_stat_activity WHERE usename=r.rolname) FROM pg_roles r WHERE rolname='bri_am7_platform_executor'").fetchone()
            return dict(project=PROJECT,database=db,owner=owner,tls=bool(c.pgconn.ssl_in_use),
                        executor_retired=role==(False,False,False,0),
                        permits=c.execute('SELECT count(*) FROM bri.am7_permit').fetchone()[0],
                        appointments=c.execute("SELECT count(*) FROM bri.am7_consumed WHERE operation='appoint'").fetchone()[0],
                        native_links=c.execute('SELECT count(*) FROM bri.auth_identity_links WHERE auth_user_id=%s',(USER,)).fetchone()[0],
                        sessions=c.execute('SELECT count(*) FROM auth.sessions WHERE user_id::text=%s',(USER,)).fetchone()[0],
                        refresh_tokens=c.execute('SELECT count(*) FROM auth.refresh_tokens WHERE user_id::text=%s AND revoked IS NOT TRUE',(USER,)).fetchone()[0])

def main(argv=None):
    args=argparse.ArgumentParser(description=__doc__);args.add_argument('command',choices=('reset','status'));mode=args.parse_args(argv).command
    if mode=='reset' and not all(s.isatty() for s in (sys.stdin,sys.stdout,sys.stderr)):
        raise Stop('Reset requires your own private unrecorded interactive terminal; never agent/piped input.')
    if 'SSLKEYLOGFILE' in os.environ or any(os.getenv(k) for k in ('LD_PRELOAD','LD_AUDIT')):
        raise Stop('TLS logging/dynamic injection is forbidden.')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));logging.disable(sys.maxsize);os.umask(0o077)
    api,ui_module=load_helpers()
    if mode=='status':
        u=api('GET');account_snapshot(u);state=check_database(database_state())
        print(json.dumps(dict(project=PROJECT,user=USER,email=EMAIL,account_confirmed=True,verified_totp_preserved=True,
             account_updated_at=u.get('updated_at'),last_sign_in_at=u.get('last_sign_in_at'),state=state,
             attempt_present=(STATE/'attempt.json').exists(),receipt_present=(STATE/'receipt.json').exists())))
        return 0
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077:
        raise Stop('Private owned regular state directory required.')
    lockfd=os.open(STATE/'reset.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(lockfd,'w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ui_module.open_operator_tty() as tty:
            ui=ui_module.LocalUI(tty);ui.confirm=input
            reset(api,ui,STATE,database_state)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except Stop as e:
        print('STOP: '+str(e),file=sys.stderr);raise SystemExit(2) from None
    except (Exception, KeyboardInterrupt):
        # Never echo HTTP exceptions, credentials, response bodies or tracebacks.
        print('STOP: private reset interrupted or failed. A write may have committed; retain the attempt and use status. No automatic retry.',file=sys.stderr)
        raise SystemExit(2) from None
