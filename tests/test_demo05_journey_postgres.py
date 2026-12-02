"""DEMO05 actual private SQL/HTTP/worker/application-brief integration.

Fixture Owner creates identities, catalogue and explicit grants; those actions
are NOT customer-operated features. Provider responses are signed fixtures.
No hosted network, credentials, publication command or retained database.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from typing import Any, cast
import subprocess
import unittest
from uuid import UUID, uuid4
from tempfile import TemporaryDirectory

import httpx
from bri.api.app import ApiSettings, create_app
from bri.api.authentication import SupabaseTokenVerifier
from bri.api.database import Database
from bri.api.csv_intake import create_staged_csv_intake_app, create_staged_csv_reader_app
from bri.api.csv_review_workspace import create_staged_csv_review_app
from bri.ingestion.csv_intake import LocalCsvQuarantine
import test_knowledge_metadata_api as metadata_api
from test_knowledge_metadata_api import encoded
from test_demo04_processing_postgres import run_worker

ROOT = Path(__file__).resolve().parents[1]
BASE = '/v1/knowledge-metadata'
ORIGIN = 'https://bwqdyibvuecgthtatrtv.supabase.co'

# Exercise the actual shipped JS composer and its fresh export gate over live
# HTTP, not an array of invented API responses. Synthetic credentials enter
# only the child's stdin and are never retained in an evidence file.
COMPOSE = r"""
import {readFileSync} from 'node:fs';
import {loadBrief,revalidateBrief,formatBriefMarkdown,profiles} from './web/src/lib/protected-intelligence.mjs';
import {buildBackendRequest} from './web/src/lib/backend-proxy.mjs';
const config=JSON.parse(readFileSync(0,'utf8'));
const read=async path=>{
 const origin=path.startsWith('/organizations/')?config.organization:config.reader;
 const requested=new URL(path,'http://isolated.invalid');
 // The actual Next catch-all decodes params before building the canonical
 // upstream path. Use that same shipped builder, not a bypassing relay.
 const target=buildBackendRequest('/v1'+decodeURIComponent(requested.pathname),requested.searchParams,
  {NODE_ENV:'development',BRI_UI_AUTH_MODE:'supabase',BRI_API_ORIGIN:origin},
  {accessToken:config.authorization.slice('Bearer '.length)});
 const response=await fetch(target.url,{headers:target.headers});
 if(!response.ok)throw Error('Protected HTTP '+response.status);
 return response.json();
};
const reports=[];
const briefs=[];
if(config.briefs){
 let refused=0;
 for(const brief of config.briefs){
  try { await revalidateBrief(brief,read); }
  catch { refused++; }
 }
 if(refused!==config.briefs.length)throw Error('Stale captured report remained exportable');
 console.log(JSON.stringify({refused}));
}else{
for(const profile of profiles){
 const brief=await loadBrief({profileId:profile.id,question:'integration pilot budget',scopeId:'team',read});
 if(!brief.evidence.length)throw Error('Expected captured approved evidence');
 await revalidateBrief(brief,read);
 const markdown=formatBriefMarkdown(brief);
 const serialized=JSON.stringify(brief);
 if(!markdown.includes('Captured citation provenance')||!serialized.includes('source_version_id'))throw Error('Missing export provenance');
 briefs.push(brief);
 reports.push({profile:profile.id,evidence:brief.evidence.length,markdown:markdown.length,json:serialized.length});
}
console.log(JSON.stringify({reports,briefs}));
}
"""


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires isolated private PostgreSQL 16.2')
class Demo05KnowledgeJourney(unittest.TestCase):
    sock: Path
    tenant: str
    actors: list[tuple[UUID, UUID, UUID]]
    connect = metadata_api.MetadataHttpTests.__dict__['connect']
    setUpClass = metadata_api.MetadataHttpTests.__dict__['setUpClass']
    setUp = metadata_api.MetadataHttpTests.setUp
    seed_catalogue = metadata_api.MetadataHttpTests.seed_catalogue
    grant = metadata_api.MetadataHttpTests.grant
    extra_actor = metadata_api.MetadataHttpTests.extra_actor
    credentials = metadata_api.MetadataHttpTests.credentials
    install = metadata_api.MetadataHttpTests.install
    loopback_reader = metadata_api.MetadataHttpTests.loopback_reader

    def prepare_csv(self):
        self.seed_catalogue()
        for role, names in {
            'bri_csv_intake': ('csv_submit_metadata_v1', 'csv_mark_ready', 'csv_review_metadata_detail_v1', 'csv_review_metadata_v1'),
            'bri_csv_worker': ('csv_claim', 'csv_complete'),
        }.items():
            for name in names:
                self.install(role, name)
        # Fixture Owner enables only these accepted routines in the disposable
        # cluster. No corresponding grants occur in an application entrypoint.
        with self.connect('postgres') as db:
            db.execute('GRANT EXECUTE ON FUNCTION bri.csv_status(text,uuid,uuid,text,uuid,uuid) TO bri_csv_intake')
            db.execute('GRANT EXECUTE ON FUNCTION bri.csv_read_published(text,uuid,uuid,uuid,text) TO bri_csv_reader')
        self.grant(0, 'knowledge:read')
        self.grant(0, 'organisation:read')
        return self.credentials()

    def test_csv_original_to_review_explicit_access_search_and_three_exported_profiles(self):
        actor, transport = self.prepare_csv()
        manifest = json.loads((ROOT / 'demo/noordlicht/manifest.json').read_text())
        document = next(item for item in manifest['documents'] if item['document_id'] == 'NL-07')
        self.assertEqual(document['format'], 'csv')
        raw = (ROOT / 'demo/noordlicht' / document['path']).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), document['sha256'])
        metadata = {**document['proposed_metadata_template'], 'primary_classification_id': 'policy'}
        fixture: dict[str, Any] = dict(identity_scope=lambda: self.connect('bri_app'), private_socket=self.sock,
                       auth_transport=transport, enable_metadata=True)
        with TemporaryDirectory() as directory:
            intake = create_staged_csv_intake_app(**fixture,
                intake_scope=lambda: self.connect('bri_csv_intake'),
                worker_scope=lambda: self.connect('bri_csv_worker'), store=LocalCsvQuarantine(directory),
                enable_knowledge_administration=True)
            review = create_staged_csv_review_app(**fixture, review_scope=lambda: self.connect('bri_csv_intake'))
            reader = create_staged_csv_reader_app(**fixture, reader_scope=lambda: self.connect('bri_csv_reader'))
            key = str(uuid4())
            headers = {**actor(2), 'Content-Type': 'text/csv', 'X-Node-ID': 'team',
                       'Idempotency-Key': key, 'X-BRI-Metadata': encoded(metadata)}
            with self.loopback_reader(intake) as submit_api:
                path = '/v1/knowledge-administration/csv/uploads'
                first = submit_api.post(path, headers=headers, content=raw)
                self.assertEqual(first.status_code, 202, first.text)
                receipt = first.json()
                self.assertEqual(receipt['state'], 'ready')
                self.assertEqual(submit_api.post(path, headers=headers, content=raw).json(), receipt)
                job = UUID(receipt['id'])
                self.assertEqual(run_worker(self, 'csv', job, directory), {'status': 'completed'})
                self.assertEqual(run_worker(self, 'csv', job, directory), {'status': 'skipped'})
                status = submit_api.get(f'/v1/sources/csv/{job}', headers=actor(2))
                self.assertEqual(status.json(), {'id': str(job), 'state': 'proposed'})
            with self.loopback_reader(review) as review_api:
                path = f'{BASE}/csv/review/{job}'
                self.assertEqual(review_api.get(path, headers=actor(2)).status_code, 404)
                detail = review_api.get(path, headers=actor(0))
                self.assertEqual(detail.status_code, 200, detail.text)
                self.assertEqual(detail.json()['proposed_metadata'], metadata)
                decision = review_api.post(path + '/decision', headers=actor(0), json={
                    'action': 'approve', 'request_id': str(uuid4()), 'metadata': metadata})
                self.assertEqual(decision.status_code, 200, decision.text)
                self.assertEqual(decision.json()['metadata_revision'], '1')
            ref = f'csv:{job}'
            with self.loopback_reader(reader) as read_api:
                self.assertEqual(read_api.get('/v1/knowledge', headers=actor(0)).json(), [])
                self.assertEqual(read_api.get(f'/v1/knowledge/{ref}', headers=actor(0)).status_code, 404)
                with self.connect('bri_migrator') as db:
                    db.execute("SELECT set_config('bri.tenant_id',%s,true)", (self.tenant,))
                    db.execute('INSERT INTO bri.knowledge_record_access VALUES (%s,%s,true)', (self.tenant, ref))
                    db.execute('INSERT INTO bri.knowledge_version_access VALUES (%s,%s,%s,true)', (self.tenant, ref, ref))
                records = read_api.get('/v1/knowledge', headers=actor(0))
                self.assertEqual(records.status_code, 200, records.text)
                self.assertEqual(len(records.json()), 1)
                search = read_api.get('/v1/knowledge/search', params={'q': 'integration pilot budget'}, headers=actor(0))
                self.assertEqual(search.status_code, 200, search.text)
                self.assertTrue(search.json()['citations'], search.text)
                record = read_api.get(f'/v1/knowledge/{ref}', headers=actor(0))
                source = read_api.get(f'/v1/sources/{ref}', headers=actor(0))
                self.assertEqual((record.status_code, source.status_code), (200, 200))
                self.assertEqual(record.json()['content_sha256'], source.json()['content_sha256'])
                self.assertEqual(record.json()['original_sha256'], sha256(raw).hexdigest())
                self.assertFalse({'object_key','storage_path','download_url','bytes'} & source.json().keys())

                owner = self
                class PrivateDatabase(Database):
                    @contextmanager
                    def _connect(self):
                        with owner.connect('bri_app') as db:
                            yield db
                verifier = SupabaseTokenVerifier(ORIGIN, 'sb_publishable_isolated_fixture',
                    client=httpx.AsyncClient(transport=transport))
                organization = create_app(settings=ApiSettings(environment='hosted-development', auth_mode='supabase'),
                    database=PrivateDatabase(ORIGIN, ''), token_verifier=verifier)
                with self.loopback_reader(organization) as org_api:
                    structure = org_api.get('/v1/organizations/structure', headers=actor(0))
                    self.assertEqual(structure.status_code, 200, structure.text)
                    self.assertIn('team', {node['node_id'] for node in structure.json()['nodes']})
                    config = {'organization': str(org_api.base_url).rstrip('/'),
                              'reader': str(read_api.base_url).rstrip('/'),
                              'authorization': actor(0)['Authorization']}
                    result = subprocess.run(['node', '--input-type=module', '-e', COMPOSE],
                        input=json.dumps(config), capture_output=True, text=True, timeout=30, cwd=ROOT)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    payload = json.loads(result.stdout)
                    reports = payload['reports']
                    self.assertEqual(len(reports), 3)
                    self.assertTrue(all(report['evidence'] and report['markdown'] and report['json'] for report in reports))
                    with self.connect('bri_migrator') as db:
                        db.execute("SELECT set_config('bri.tenant_id',%s,true)", (self.tenant,))
                        db.execute('UPDATE bri.knowledge_version_access SET readable=false WHERE tenant_id=%s AND source_version_id=%s',
                                   (self.tenant, ref))
                    self.assertEqual(org_api.get('/v1/organizations/structure', headers=actor(0)).status_code, 200)
                    self.assertEqual(read_api.get(f'/v1/knowledge/{ref}', headers=actor(0)).status_code, 404)
                    self.assertFalse(read_api.get('/v1/knowledge/search', params={'q': 'integration pilot budget'}, headers=actor(0)).json()['citations'])
                    denied = subprocess.run(['node', '--input-type=module', '-e', COMPOSE],
                        input=json.dumps({**config, 'briefs': payload['briefs']}), capture_output=True,
                        text=True, timeout=30, cwd=ROOT)
                    self.assertEqual(denied.returncode, 0, denied.stderr)
                    self.assertEqual(json.loads(denied.stdout), {'refused': 3})

    def test_xlsx_real_processing_and_independent_metadata_review_do_not_publish_or_grant_reads(self):
        from bri.api.xlsx_intake import create_staged_xlsx_intake_app
        from bri.api.xlsx_governance import create_staged_xlsx_governance_app
        from bri.ingestion.xlsx_intake import LocalXlsxQuarantine

        self.seed_catalogue()
        for role, names in {
            'bri_xlsx_submitter': ('xlsx_submit_metadata_v1',),
            'bri_xlsx_reviewer': ('xlsx_review_metadata_detail_v1', 'xlsx_review_metadata_v1'),
        }.items():
            for name in names:
                self.install(role, name)
        with self.connect('postgres') as db:
            db.execute('GRANT EXECUTE ON FUNCTION bri.xlsx_mark_ready(text,uuid,uuid,uuid,text,uuid,uuid) TO bri_xlsx_submitter')
            db.execute('CREATE ROLE bri_xlsx_worker LOGIN NOINHERIT NOBYPASSRLS; GRANT USAGE ON SCHEMA bri TO bri_xlsx_worker')
            db.execute('GRANT EXECUTE ON FUNCTION bri.xlsx_claim(uuid,uuid), '
                       'bri.xlsx_complete(uuid,integer,text,text,integer,integer,text,text,text,uuid), '
                       'bri.xlsx_fail(uuid,integer,text,uuid) TO bri_xlsx_worker')
        actor, transport = self.credentials()
        manifest = json.loads((ROOT / 'demo/noordlicht/manifest.json').read_text())
        document = next(item for item in manifest['documents'] if item['document_id'] == 'NL-02')
        raw = (ROOT / 'demo/noordlicht' / document['path']).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), document['sha256'])
        metadata = {**document['proposed_metadata_template'], 'primary_classification_id': 'policy'}
        fixture: dict[str, Any] = dict(identity_scope=lambda: self.connect('bri_app'), private_socket=self.sock,
                                      auth_transport=transport, enable_metadata=True)
        with TemporaryDirectory() as directory:
            intake = create_staged_xlsx_intake_app(**fixture,
                submitter_scope=lambda: self.connect('bri_xlsx_submitter'),
                worker_scope=lambda: self.connect('bri_xlsx_worker'), store=cast(Any, LocalXlsxQuarantine(directory)))
            review = create_staged_xlsx_governance_app(**fixture,
                review_scope=lambda: self.connect('bri_xlsx_reviewer'),
                reader_scope=lambda: self.connect('bri_xlsx_reader'))
            with self.loopback_reader(intake) as api:
                response = api.post(BASE + '/xlsx/uploads', headers={**actor(2),
                    'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    'X-Node-ID': 'team', 'Idempotency-Key': str(uuid4()), 'X-BRI-Metadata': encoded(metadata)}, content=raw)
                self.assertEqual(response.status_code, 202, response.text)
                self.assertEqual(response.json()['state'], 'ready')
                job = UUID(response.json()['id'])
            self.assertEqual(run_worker(self, 'xlsx', job, directory), {'status': 'completed'})
            self.assertEqual(run_worker(self, 'xlsx', job, directory), {'status': 'skipped'})
            with self.loopback_reader(review) as api:
                path = f'{BASE}/xlsx/review/{job}'
                self.assertEqual(api.get(path, headers=actor(2)).status_code, 404)
                pending = api.get(path, headers=actor(0))
                self.assertEqual(pending.status_code, 200, pending.text)
                self.assertEqual(pending.json()['proposed_metadata'], metadata)
                approved = api.post(path + '/decision', headers=actor(0), json={
                    'action': 'approve', 'request_id': str(uuid4()), 'metadata': metadata})
                self.assertEqual(approved.status_code, 200, approved.text)
                self.assertEqual(approved.json()['metadata_revision'], '1')
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.xlsx_validated_knowledge WHERE job_id=%s',
                                            (job,)).fetchone(), (1,))
                for table in ('xlsx_publication_events', 'xlsx_record_access', 'xlsx_version_access'):
                    self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s',
                                                (self.tenant,)).fetchone(), (0,))


if __name__ == '__main__':
    unittest.main()
