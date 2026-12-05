"""Explicit hosted configuration; no fixture/socket mode in production assembly."""
from contextlib import contextmanager
import base64
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import psycopg
from bri.api.authentication import SupabaseTokenVerifier
from bri.api.database import EXPECTED_PROJECT_REF, EXPECTED_POOLER_HOST
from .app import create_app
from .repository import Commands
from .storage import PrivateVolume


_FLAG='BRI_DEMO05_HOSTED_INGESTION_ENABLED'
_CERT=Path(__file__).resolve().parents[3] / 'deploy/supabase-root-2021.crt'


def approved_dsn(value, role):
    try:
        d=urlsplit(value)
        q=parse_qs(d.query,keep_blank_values=True)
        user=unquote(d.username or '')
        return (d.scheme in {'postgres','postgresql'} and d.path=='/postgres' and not d.fragment
            and q=={'sslmode':['verify-full']} and d.port==5432 and bool(d.password)
            and ((d.hostname==f'db.{EXPECTED_PROJECT_REF}.supabase.co' and user==role)
              or (d.hostname==EXPECTED_POOLER_HOST and user==f'{role}.{EXPECTED_PROJECT_REF}')))
    except (ValueError,TypeError):
        return False


def _preflight(env):
    if (any(k.startswith('PG') and not (k=='PGSSLROOTCERT' and env[k]==str(_CERT)) for k in env) or 'SSLKEYLOGFILE' in env
            or any(env.get(k) for k in ('SUPABASE_SERVICE_ROLE_KEY','SUPABASE_SECRET_KEY'))):
        raise ValueError('Inherited privileged/transport configuration forbidden')
    if env.get(_FLAG)!='true' or env.get('BRI_DEMO05_VOLUME_APPROVED')!='true':
        raise ValueError('Hosted ingestion and mounted volume operator approval required')


def connection_scope(env,variable,role):
    value=env.get(variable,'')
    if not approved_dsn(value,role):
        raise ValueError('Approved project, restricted login and verify-full TLS required')

    @contextmanager
    def connect():
        # Never let inherited libpq or TLS key logging settings alter custody.
        _preflight(os.environ)
        with psycopg.connect(value,connect_timeout=5,autocommit=True,sslrootcert=str(_CERT)) as db:
            if db.info.user!=role:
                raise ValueError('Unexpected hosted database role')
            yield db
    return connect


def _public_key(value):
    if value.startswith('sb_publishable_') and len(value)>20:
        return value
    try:
        segment=value.split('.')[1]
        if json.loads(base64.urlsafe_b64decode(segment+'='*(-len(segment)%4))).get('role')=='anon':
            return value
    except (ValueError,IndexError,AttributeError):
        pass
    raise ValueError('Public provider API key required; privileged keys forbidden')


def _volume(env):
    root=Path(env.get('BRI_DEMO05_VOLUME_ROOT',''))
    if (str(root)!=env.get('RAILWAY_VOLUME_MOUNT_PATH') or not os.path.ismount(root)):
        raise ValueError('Dedicated Railway mounted volume required')
    return PrivateVolume(root,approved=True)


def worker_environment():
    env=os.environ
    _preflight(env)
    _volume(env)
    for fmt in ('CSV','XLSX'):
        connection_scope(env,f'BRI_DEMO05_{fmt}_WORKER_DATABASE_URL',f'bri_{fmt.lower()}_worker')
    names={_FLAG,'BRI_DEMO05_VOLUME_APPROVED','BRI_DEMO05_VOLUME_ROOT','RAILWAY_VOLUME_MOUNT_PATH',
           'BRI_DEMO05_HOSTED_WORKER_ENABLED','BRI_DEMO05_CSV_WORKER_DATABASE_URL',
           'BRI_DEMO05_XLSX_WORKER_DATABASE_URL','PATH','LANG','TMPDIR'}
    # No identity/intake DB URLs, Supabase keys, user tokens or ambient secrets.
    child={k:v for k,v in env.items() if k in names}
    child['BRI_DEMO05_PARENT_PID']=str(os.getpid())
    return child


def from_environment():
    env=os.environ
    if env.get(_FLAG)!='true':
        return create_app()
    _preflight(env)
    identity=connection_scope(env,'DATABASE_URL','bri_app')
    csv=connection_scope(env,'BRI_DEMO05_CSV_DATABASE_URL','bri_csv_intake')
    xlsx=connection_scope(env,'BRI_DEMO05_XLSX_DATABASE_URL','bri_xlsx_submitter')
    verifier=SupabaseTokenVerifier(env.get('SUPABASE_URL',''),_public_key(env.get('SUPABASE_PUBLISHABLE_KEY','')))
    volume=_volume(env)
    csv_reads=env.get('BRI_DEMO05_GOVERNED_CSV_READ_ENABLED')=='true'
    reader=connection_scope(env,'BRI_DEMO05_CSV_READER_DATABASE_URL','bri_csv_reader') if csv_reads else None
    reviewer=connection_scope(env,'BRI_DEMO05_XLSX_REVIEWER_DATABASE_URL','bri_xlsx_reviewer') if env.get('BRI_DEMO05_XLSX_REVIEWER_DATABASE_URL') else None
    catalogue=connection_scope(env,'BRI_DEMO05_CATALOGUE_DATABASE_URL','bri_classification_catalogue') if env.get('BRI_DEMO05_CATALOGUE_DATABASE_URL') else None
    return create_app(enabled=True,identity_scope=identity,csv_scope=csv,xlsx_scope=xlsx,
                      verifier=verifier,volume=volume,xlsx_review_scope=reviewer,catalogue_scope=catalogue,
                      governed_csv_reads=csv_reads,csv_reader_scope=reader)


def workers_from_environment():
    env=os.environ
    _preflight(env)
    volume=_volume(env)
    from .worker import Worker
    return [Worker(volume,Commands(connection_scope(env,f'BRI_DEMO05_{fmt.upper()}_WORKER_DATABASE_URL',
                    f'bri_{fmt}_worker'),f'bri_{fmt}_worker'),fmt) for fmt in ('csv','xlsx')]
