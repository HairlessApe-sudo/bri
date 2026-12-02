"""Synthetic private DB + filesystem + separate worker process, no hosted traffic."""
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

import test_csv_intake_postgres as csv_pg
import test_xlsx_intake_postgres as xlsx_pg
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / 'scripts/demo04/processing_once.py'


def run_worker(case, fmt, job, directory):
    env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
    env.update(BRI_ENVIRONMENT='local', BRI_AUTH_MODE='disabled', BRI_DEMO04_LOCAL_PROCESSING_ENABLED='true')
    result = subprocess.run([sys.executable, str(ENTRY), '--format', fmt, '--job', str(job),
                             '--socket', str(case.sock), '--quarantine', directory],
                            env=env, capture_output=True, text=True, timeout=30, cwd=ROOT)
    case.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
    case.assertNotIn(directory, result.stdout)
    return json.loads(result.stdout)


def submit_http(case, fmt, directory, raw):
    """Use accepted signed provider fixture, actual socket HTTP and actual DB."""
    from contextlib import contextmanager
    import httpx
    from test_authentication import make_token, auth_server_response
    from test_csv_intake_api import StagedCsvPostgres
    from bri.api.csv_intake import create_staged_csv_intake_app
    from bri.api.xlsx_intake import create_staged_xlsx_intake_app
    from bri.ingestion.csv_intake import LocalCsvQuarantine
    from bri.ingestion.xlsx_intake import LocalXlsxQuarantine

    @contextmanager
    def flow():
        identity = case.actors[2] if fmt == 'csv' else case.identity
        _, uid, sid = identity
        token = make_token(sub=str(uid), session_id=str(sid))
        headers = {'Authorization': f'Bearer {token}'}
        transport = httpx.MockTransport(lambda req: auth_server_response(req, user_id=str(uid)))
        shared = dict(identity_scope=lambda: case.connect('bri_app'), private_socket=case.sock,
                      auth_transport=transport, worker_scope=lambda: case.connect(f'bri_{fmt}_worker'))
        if fmt == 'csv':
            app = create_staged_csv_intake_app(**shared, intake_scope=lambda: case.connect('bri_csv_intake'),
                                               store=LocalCsvQuarantine(directory))
        else:
            app = create_staged_xlsx_intake_app(**shared, submitter_scope=lambda: case.connect('bri_xlsx_submitter'),
                                                store=LocalXlsxQuarantine(directory))
        with StagedCsvPostgres.loopback_reader(case, app) as client:
            media = 'text/csv' if fmt == 'csv' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            prefix = '/v1/sources/csv' if fmt == 'csv' else '/v1/intake/xlsx'
            response = client.post(prefix, headers={**headers, 'Content-Type': media,
                                   'X-Node-ID': 'team', 'Idempotency-Key': str(uuid4())}, content=raw)
            case.assertEqual(response.status_code, 202, response.text)
            yield client, headers, UUID(response.json()['id'])
    return flow()


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires private PostgreSQL 16')
class CsvProcessingPostgresTests(unittest.TestCase):
    connect = csv_pg.CsvIntakePostgresTests.__dict__['connect']
    setUpClass = csv_pg.CsvIntakePostgresTests.__dict__['setUpClass']
    setUp = csv_pg.CsvIntakePostgresTests.setUp
    intake = csv_pg.CsvIntakePostgresTests.intake
    submit = csv_pg.CsvIntakePostgresTests.submit

    def test_exact_ready_csv_is_processed_once_without_publication_or_read_grants(self):
        from bri.ingestion.csv_intake import LocalCsvQuarantine
        raw = b'field\nvalue\n'
        with TemporaryDirectory() as directory, submit_http(self, 'csv', directory, raw) as (client, headers, job):
            with self.connect('postgres') as db:
                key = db.execute('SELECT object_key FROM bri.csv_jobs WHERE job_id=%s', (job,)).fetchone()[0]
            store = LocalCsvQuarantine(directory)
            result = run_worker(self, 'csv', job, directory)
            self.assertEqual(result, {'status': 'completed'})
            self.assertEqual(run_worker(self, 'csv', job, directory), {'status': 'skipped'})
            status = client.get(f'/v1/sources/csv/{job}', headers=headers)
            self.assertEqual(status.status_code, 200, status.text)
            self.assertEqual(status.json(), {'id': str(job), 'state': 'proposed'})
            self.assertEqual(store.read_verified(self.tenant, str(key), sha256(raw).hexdigest(), len(raw)), raw)
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT state,attempt FROM bri.csv_jobs WHERE job_id=%s', (job,)).fetchone(), ('proposed', 1))
            for table in ('validated_knowledge', 'knowledge_record_access', 'knowledge_version_access'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s', (self.tenant,)).fetchone(), (0,))


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires private PostgreSQL 16')
class XlsxProcessingPostgresTests(unittest.TestCase):
    connect = xlsx_pg.XlsxIntakePostgresTests.__dict__['connect']
    setUpClass = xlsx_pg.XlsxIntakePostgresTests.__dict__['setUpClass']
    setUp = xlsx_pg.XlsxIntakePostgresTests.setUp
    call = xlsx_pg.XlsxIntakePostgresTests.call
    submitter = xlsx_pg.XlsxIntakePostgresTests.submitter

    def test_exact_workbook_is_processed_once_without_publication_or_read_grants(self):
        from bri.ingestion.xlsx_intake import LocalXlsxQuarantine
        book = Workbook()
        book.active.append(['Synthetic hearing'])
        book.active.append(['Fictional timetable'])
        out = BytesIO()
        book.save(out)
        raw = out.getvalue()
        with TemporaryDirectory() as directory, submit_http(self, 'xlsx', directory, raw) as (client, headers, job):
            with self.connect('postgres') as db:
                key = str(db.execute('SELECT artifact_key FROM bri.xlsx_jobs WHERE job_id=%s', (job,)).fetchone()[0])
            store = LocalXlsxQuarantine(directory)
            self.assertEqual(run_worker(self, 'xlsx', job, directory), {'status': 'completed'})
            self.assertEqual(run_worker(self, 'xlsx', job, directory), {'status': 'skipped'})
            status = client.get(f'/v1/intake/xlsx/{job}', headers=headers)
            self.assertEqual(status.status_code, 200, status.text)
            self.assertEqual(status.json(), {'id': str(job), 'state': 'proposed'})
            self.assertEqual(store.read_verified(self.tenant, job, key, sha256(raw).hexdigest(), len(raw)), raw)
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT state,attempt FROM bri.xlsx_jobs WHERE job_id=%s', (job,)).fetchone(), ('proposed', 1))
            for table in ('xlsx_validated_knowledge', 'xlsx_publication_events', 'xlsx_record_access', 'xlsx_version_access'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s', (self.tenant,)).fetchone(), (0,))
