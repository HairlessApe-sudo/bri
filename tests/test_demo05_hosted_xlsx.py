"""Signed HTTP XLSX + restricted SQL + immutable private volume + real child worker."""
import json
import os
import subprocess
import sys
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import httpx
from openpyxl import Workbook
import test_xlsx_intake_postgres as pg
from test_demo05_hosted_postgres import install_boundary, ROOT


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'),'requires isolated PG16')
class HostedXlsxTests(unittest.TestCase):
    connect=pg.XlsxIntakePostgresTests.__dict__['connect']
    setUp=pg.XlsxIntakePostgresTests.setUp

    @classmethod
    def setUpClass(cls):
        pg.XlsxIntakePostgresTests.setUpClass.__func__(cls)
        install_boundary(cls,'xlsx')

    def test_signed_http_xlsx_and_separate_worker_process(self):
        from bri.api.authentication import SupabaseTokenVerifier
        from bri.hosted_ingestion.app import create_app
        from bri.hosted_ingestion.storage import PrivateVolume
        from test_authentication import make_token,auth_server_response
        from test_csv_intake_api import StagedCsvPostgres
        _,uid,sid=self.identity
        provider=httpx.AsyncClient(transport=httpx.MockTransport(lambda req:auth_server_response(req,user_id=str(uid))),trust_env=False)
        verifier=SupabaseTokenVerifier('https://bwqdyibvuecgthtatrtv.supabase.co','synthetic',client=provider)
        book=Workbook()
        book.active.append(['Fictional hearing'])
        book.active.append(['Tuesday'])
        stream=BytesIO()
        book.save(stream)
        raw=stream.getvalue()
        headers={'Authorization':'Bearer '+make_token(sub=str(uid),session_id=str(sid)),
                 'X-Node-ID':'team','Idempotency-Key':str(uuid4()),
                 'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
        with TemporaryDirectory() as directory:
            root=Path(directory)
            for fmt in ('csv','xlsx'):
                (root/fmt).mkdir(mode=0o700)
            volume=PrivateVolume(root,approved=True)
            app=create_app(enabled=True,identity_scope=lambda:self.connect('bri_app'),
                           csv_scope=lambda:self.connect('bri_csv_intake'),
                           xlsx_scope=lambda:self.connect('bri_xlsx_submitter'),verifier=verifier,volume=volume)
            with StagedCsvPostgres.loopback_reader(self,app) as client:
                response=client.post('/v1/intake/xlsx',headers=headers,content=raw)
                self.assertEqual(response.status_code,202,response.text)
                data=response.json()
                job=UUID(data['id'])
                self.assertEqual(data,{'id':str(job),'state':'ready'})
                with self.connect('bri_migrator') as db:
                    db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_xlsx_worker',%s)",(self.tenant,))
                self.assertEqual(run_isolated_worker(self,'xlsx',directory),{'status':'completed'})
                self.assertEqual(run_isolated_worker(self,'xlsx',directory),{'status':'idle'})
                status=client.get('/v1/intake/xlsx/'+str(job),headers={'Authorization':headers['Authorization']})
                self.assertEqual(status.json(),{'id':str(job),'state':'proposed'})
                # Identical intent remains historical receipt, never another job.
                self.assertEqual(client.post('/v1/intake/xlsx',headers=headers,content=raw).json(),status.json())
                self.assertEqual(client.post('/v1/intake/xlsx',headers=headers,content=raw+b'changed').status_code,409)
                self.assertEqual(client.get('/v1/intake/xlsx/'+str(job),headers={}).status_code,401)
                self.assertEqual(client.get('/v1/intake/xlsx/'+str(uuid4()),headers={'Authorization':headers['Authorization']}).status_code,404)
            with self.connect('postgres') as db:
                row=db.execute('SELECT state,attempt,artifact_key FROM bri.xlsx_jobs WHERE job_id=%s',(job,)).fetchone()
                self.assertEqual(row[:2],('proposed',1))
                self.assertEqual(volume.xlsx.read_verified(self.tenant,job,str(row[2]),sha256(raw).hexdigest(),len(raw)),raw)
                for table in ('xlsx_validated_knowledge','xlsx_publication_events','xlsx_record_access','xlsx_version_access'):
                    self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s',(self.tenant,)).fetchone(),(0,))
            with self.connect('bri_xlsx_worker') as db:
                self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.xlsx_claim(uuid,uuid)','EXECUTE')").fetchone(),(False,))


def run_isolated_worker(case,fmt,directory):
    # Only the test's trusted bootstrap constructs this socket scope. Production
    # runtime.py has no socket escape hatch; server selection still chooses job.
    code='''import json,sys
from contextlib import contextmanager
from pathlib import Path
import psycopg
from bri.hosted_ingestion.repository import Commands
from bri.hosted_ingestion.storage import PrivateVolume
from bri.hosted_ingestion.worker import Worker
fmt,socket,root=sys.argv[1:]
role='bri_'+fmt+'_worker'
@contextmanager
def scope():
    with psycopg.connect(host=socket,user=role,dbname='postgres',port=5432,autocommit=True) as db:
        yield db
print(json.dumps({'status':Worker(PrivateVolume(Path(root),approved=True),Commands(scope,role),fmt).once()}))
'''
    result=subprocess.run([sys.executable,'-c',code,fmt,str(case.sock),directory],
        env={'PATH':os.environ.get('PATH',''),'PYTHONPATH':str(ROOT/'src'),'LANG':'C.UTF-8',
             'TMPDIR':os.environ.get('TMPDIR','/home/black/.hermes/cache/scratch')},
        cwd=ROOT,timeout=30,capture_output=True,text=True)
    case.assertEqual(result.returncode,0,(result.stdout,result.stderr))
    return json.loads(result.stdout)
