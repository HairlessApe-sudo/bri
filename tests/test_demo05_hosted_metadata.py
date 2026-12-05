"""Hosted-native metadata on real TCP PG16 + signed HTTP, no hosted writes."""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID,uuid4

import httpx
import psycopg
import test_knowledge_metadata_postgres as pg
from test_demo05_hosted_postgres import install_boundary
import test_csv_intake_api as csv_api
from test_authentication import auth_server_response,make_token


class RuntimeConfigTests(unittest.TestCase):
    def test_environment_wires_separate_default_off_csv_mode_and_optional_roles(self):
        from unittest.mock import patch
        from bri.hosted_ingestion.runtime import from_environment
        env={'BRI_DEMO05_HOSTED_INGESTION_ENABLED':'true','BRI_DEMO05_VOLUME_APPROVED':'true',
             'BRI_DEMO05_GOVERNED_CSV_READ_ENABLED':'true','SUPABASE_URL':'https://bwqdyibvuecgthtatrtv.supabase.co',
             'SUPABASE_PUBLISHABLE_KEY':'sb_publishable_synthetic_candidate_only'}
        names={'DATABASE_URL':'bri_app','BRI_DEMO05_CSV_DATABASE_URL':'bri_csv_intake',
               'BRI_DEMO05_XLSX_DATABASE_URL':'bri_xlsx_submitter','BRI_DEMO05_XLSX_REVIEWER_DATABASE_URL':'bri_xlsx_reviewer',
               'BRI_DEMO05_CATALOGUE_DATABASE_URL':'bri_classification_catalogue','BRI_DEMO05_CSV_READER_DATABASE_URL':'bri_csv_reader'}
        for name,role in names.items():
            env[name]=f'postgresql://{role}:synthetic@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full'
        with patch.dict(os.environ,env,clear=True),patch('bri.hosted_ingestion.runtime._volume'), \
             patch('bri.hosted_ingestion.runtime.create_app') as assembled:
            from_environment()
            self.assertTrue(assembled.call_args.kwargs.get('governed_csv_reads'))
            for field in ('csv_reader_scope','catalogue_scope','xlsx_review_scope'):
                self.assertTrue(callable(assembled.call_args.kwargs.get(field)),field)
        env.pop('BRI_DEMO05_GOVERNED_CSV_READ_ENABLED')
        with patch.dict(os.environ,env,clear=True),patch('bri.hosted_ingestion.runtime._volume'), \
             patch('bri.hosted_ingestion.runtime.create_app') as assembled:
            from_environment()
            self.assertFalse(assembled.call_args.kwargs.get('governed_csv_reads'))
            self.assertIsNone(assembled.call_args.kwargs.get('csv_reader_scope'))


@unittest.skipUnless(os.environ.get('BRI_TEST_PG_BIN'),'requires isolated PG16')
class HostedMetadataTests(unittest.TestCase):
    connect=pg.MetadataPostgresTests.__dict__['connect']
    setUp=pg.MetadataPostgresTests.setUp
    seed_catalogue=pg.MetadataPostgresTests.seed_catalogue

    @classmethod
    def setUpClass(cls):
        pg.MetadataPostgresTests.setUpClass.__func__(cls)
        install_boundary(cls,'csv')
        # Prove hosted counterparts on a TCP connection: socket-only fixture
        # functions must still reject this server even through its Unix socket.
        binary=Path(os.environ['BRI_TEST_PG_BIN'])
        cls.tcp_host='127.88.0.5'
        subprocess.run([str(binary/'pg_ctl'),'-D',str(cls.sock/'data'),'-m','fast','-w',
            'restart','-l',str(cls.sock/'tcp.log'),'-o',f'-k {cls.sock} -c listen_addresses={cls.tcp_host} -c timezone=UTC'],
            check=True,capture_output=True,text=True,timeout=45)

    @contextmanager
    def tcp(self,role):
        with psycopg.connect(host=self.tcp_host,port=5432,dbname='postgres',user=role,autocommit=True) as db:
            yield db

    @contextmanager
    def api(self,*,deployment=False,**extra):
        from bri.api.authentication import SupabaseTokenVerifier
        from bri.hosted_ingestion.app import create_app
        from bri.hosted_ingestion.storage import PrivateVolume
        allowed={}
        def headers(who):
            _,uid,sid=self.actors[who]
            bearer='Bearer '+make_token(sub=str(uid),session_id=str(sid))
            allowed[bearer]=str(uid)
            return {'Authorization':bearer}
        def provider(req):
            uid=allowed.get(req.headers.get('authorization'))
            return auth_server_response(req,user_id=uid or '',status=200 if uid else 401)
        verifier=SupabaseTokenVerifier('https://bwqdyibvuecgthtatrtv.supabase.co','synthetic',
            client=httpx.AsyncClient(transport=httpx.MockTransport(provider),trust_env=False))
        with TemporaryDirectory() as directory:
            root=Path(directory)
            for fmt in ('csv','xlsx'):
                (root/fmt).mkdir(mode=0o700)
            volume=PrivateVolume(root,approved=True)
            app=create_app(enabled=True,identity_scope=lambda:self.tcp('bri_app'),
                csv_scope=lambda:self.tcp('bri_csv_intake'),xlsx_scope=lambda:self.tcp('bri_xlsx_submitter'),
                verifier=verifier,volume=volume,**extra)
            if deployment:
                import importlib.util
                from unittest.mock import patch
                spec=importlib.util.spec_from_file_location('demo05_hosted_backend_probe',Path(__file__).resolve().parents[1]/'deploy/backend.py')
                module=importlib.util.module_from_spec(spec)
                with patch.dict(os.environ,{'DATABASE_URL':'','BRI_ENVIRONMENT':'hosted-development',
                    'BRI_AUTH_MODE':'disabled','BRI_DEV_AUTH_ENABLED':'false','BRI_DEMO05_HOSTED_INGESTION_ENABLED':'true',
                    'BRI_DEMO05_GOVERNED_CSV_READ_ENABLED':'true' if extra.get('governed_csv_reads') else 'false'}), \
                    patch('bri.hosted_ingestion.runtime.from_environment',return_value=app):
                    spec.loader.exec_module(module)
                app=module.app
            with csv_api.StagedCsvPostgres.loopback_reader(self,app) as client:
                yield client,headers,volume

    def test_every_directly_granted_hosted_entry_qualifies_its_login_in_sql(self):
        roles=['bri_csv_intake','bri_csv_worker','bri_xlsx_submitter','bri_xlsx_worker',
               'bri_xlsx_reviewer','bri_csv_reader','bri_classification_catalogue']
        with self.connect('postgres') as db:
            entries=db.execute("SELECT r.rolname,p.proname,oidvectortypes(p.proargtypes),a.is_grantable "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "CROSS JOIN LATERAL aclexplode(p.proacl) a JOIN pg_roles r ON r.oid=a.grantee "
                "WHERE n.nspname='bri' AND left(p.proname,7)='hosted_' AND a.privilege_type='EXECUTE' "
                "AND r.rolname::text=ANY(%s) ORDER BY r.rolname,p.proname",(roles,)).fetchall()
        self.assertEqual({row[0] for row in entries},set(roles))
        self.assertTrue(all(not row[3] for row in entries))
        for role in roles:
            with self.tcp(role) as db:
                self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.hosted_role(text)','EXECUTE')").fetchone(),(False,))
            with self.connect('postgres') as db: db.execute('ALTER ROLE '+role+' INHERIT')
            try:
                with self.tcp(role) as db:
                    for who,name,types,_ in entries:
                        if who!=role: continue
                        arguments=types.split(', ') if types else []
                        self.assertTrue(set(arguments)<={'text','uuid','integer','boolean','jsonb'})
                        query='SELECT * FROM bri.'+name+'('+','.join('NULL::'+kind for kind in arguments)+')'
                        with self.subTest(role=role,routine=name),self.assertRaises(psycopg.errors.InsufficientPrivilege):
                            db.execute(query)
            finally:
                with self.connect('postgres') as db: db.execute('ALTER ROLE '+role+' NOINHERIT')

    def test_deployment_dispatches_metadata_and_explicit_csv_mode_but_keeps_native_liveness(self):
        pg.MetadataPostgresTests.grant(self,0,'knowledge:read','team')
        self.seed_catalogue()
        with self.api(deployment=True,governed_csv_reads=True,csv_reader_scope=lambda:self.tcp('bri_csv_reader')) as (api,actor,_):
            selected=api.get('/v1/knowledge-metadata/catalogue/selection/csv_submit/team',headers=actor(2))
            self.assertEqual(selected.status_code,200,selected.text)
            read=api.get('/v1/knowledge',headers=actor(0))
            self.assertEqual(read.status_code,200,read.text)
            self.assertEqual(read.json(),[])
            self.assertEqual(api.get('/live').json(),{'status':'ok'})
            self.assertEqual(api.get('/v2/knowledge/search',headers=actor(0)).status_code,404)

    def test_explicit_csv_only_a13_reader_requires_approval_and_both_allows_over_tcp(self):
        from bri.hosted_ingestion.repository import Commands
        from bri.hosted_ingestion.worker import Worker
        pg.MetadataPostgresTests.grant(self,0,'knowledge:read','team')
        self.seed_catalogue()
        encoded=base64.urlsafe_b64encode(json.dumps(pg.META).encode()).rstrip(b'=').decode()
        with self.api(governed_csv_reads=True,csv_reader_scope=lambda:self.tcp('bri_csv_reader')) as (api,actor,volume):
            headers={**actor(2),'X-Node-ID':'team','Idempotency-Key':str(uuid4()),'Content-Type':'text/csv','X-BRI-Metadata':encoded}
            uploaded=api.post('/v1/knowledge-administration/csv/uploads',headers=headers,
                content=b'topic,note\nFirst,preview\nLater,Needle evidence supports a fictional council.\n')
            self.assertEqual(uploaded.status_code,202,uploaded.text)
            job=uploaded.json()['id']; record='csv:'+job
            with self.connect('bri_migrator') as db:
                db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_csv_worker',%s)",(self.tenant,))
            self.assertEqual(Worker(volume,Commands(lambda:self.tcp('bri_csv_worker'),'bri_csv_worker'),'csv').once(),'completed')
            approved=api.post('/v1/knowledge-metadata/csv/review/'+job+'/decision',headers=actor(0),
                             json={'action':'approve','request_id':str(uuid4())})
            self.assertEqual(approved.status_code,200,approved.text)
            self.assertEqual(api.get('/v1/knowledge',headers=actor(0)).json(),[])
            self.assertEqual(api.get('/v1/knowledge/'+record,headers=actor(0)).status_code,404)
            with self.connect('bri_migrator') as db:
                db.execute("SELECT set_config('bri.tenant_id',%s,true)",(self.tenant,))
                db.execute('INSERT INTO bri.knowledge_record_access VALUES (%s,%s,true)',(self.tenant,record))
            self.assertEqual(api.get('/v1/knowledge',headers=actor(0)).json(),[])
            with self.connect('bri_migrator') as db:
                db.execute("SELECT set_config('bri.tenant_id',%s,true)",(self.tenant,))
                db.execute('INSERT INTO bri.knowledge_version_access VALUES (%s,%s,%s,true)',(self.tenant,record,record))
            listing=api.get('/v1/knowledge',headers=actor(0))
            self.assertEqual(listing.status_code,200,listing.text)
            self.assertEqual([x['record_id'] for x in listing.json()],[record])
            self.assertNotIn('Needle',listing.json()[0]['content'])
            search=api.get('/v1/knowledge/search',params={'q':'Needle evidence'},headers=actor(0))
            self.assertEqual(search.status_code,200,search.text)
            self.assertEqual(search.json()['status'],'supported')
            detail=api.get('/v1/knowledge/'+record,headers=actor(0))
            source=api.get('/v1/sources/'+record,headers=actor(0))
            self.assertEqual(detail.status_code,200,detail.text); self.assertEqual(source.status_code,200,source.text)
            self.assertIn(search.json()['citations'][0]['excerpt'],detail.json()['content'])
            self.assertEqual(source.json()['content_sha256'],detail.json()['content_sha256'])
            self.assertEqual(api.get('/v1/reports/published-knowledge-inventory?scope_node_id=team',headers=actor(0)).status_code,404)
            with self.tcp('bri_app') as db:
                db.execute("SELECT set_config('bri.tenant_id',%s,false)",(self.tenant,))
                self.assertEqual(db.execute('SELECT count(*) FROM bri.source_records WHERE source_id=%s',(record,)).fetchone(),(0,))
            with self.connect('bri_migrator') as db:
                db.execute("SELECT set_config('bri.tenant_id',%s,true)",(self.tenant,))
                db.execute('UPDATE bri.knowledge_version_access SET readable=false WHERE tenant_id=%s AND source_id=%s',(self.tenant,record))
            self.assertEqual(api.get('/v1/knowledge',headers=actor(0)).json(),[])
            self.assertEqual(api.get('/v1/knowledge/'+record,headers=actor(0)).status_code,404)
            self.assertEqual(api.get('/v1/sources/'+record,headers=actor(0)).status_code,404)

    def test_sql_caller_exact_provider_edge_and_absent_grantor_are_null_safe(self):
        def select():
            with self.tcp('bri_csv_worker') as db:
                return db.execute("SELECT bri.hosted_next_job('csv')").fetchone()
        with self.connect('postgres') as db:
            db.execute('GRANT bri_csv_worker TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE')
        try:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege): select()
        finally:
            with self.connect('postgres') as db: db.execute('REVOKE bri_csv_worker FROM postgres')
        # A plain PG cluster's bootstrap grantor is named postgres; model the
        # provider namespace with supported role DDL, not pg_auth_members edits.
        with self.connect('postgres') as db:
            db.execute('CREATE ROLE demo05_provider_bootstrap SUPERUSER LOGIN NOINHERIT')
        try:
            with self.connect('demo05_provider_bootstrap') as bootstrap:
                bootstrap.execute('ALTER ROLE postgres RENAME TO supabase_admin; CREATE ROLE postgres NOLOGIN NOINHERIT')
                bootstrap.commit()
                try:
                    bootstrap.execute('GRANT bri_csv_worker TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE GRANTED BY supabase_admin')
                    bootstrap.commit()
                    with self.tcp('bri_csv_worker') as observer:
                        self.assertEqual(observer.execute("SELECT member::regrole::text,grantor::regrole::text,admin_option,inherit_option,set_option FROM pg_auth_members WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='bri_csv_worker')").fetchall(),
                                         [('postgres','supabase_admin',True,False,False)])
                    self.assertEqual(select(),(None,))
                finally:
                    bootstrap.rollback()
                    bootstrap.execute('REVOKE bri_csv_worker FROM postgres GRANTED BY supabase_admin; DROP ROLE postgres; ALTER ROLE supabase_admin RENAME TO postgres')
                    bootstrap.commit()
        finally:
            with self.connect('postgres') as db:
                db.execute('DROP ROLE demo05_provider_bootstrap')

    def test_original_xlsx_socket_positive_tcp_denial_and_private_acl_remain_intact(self):
        signature='bri.xlsx_submit(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid)'
        identity=self.actors[2]
        params=(self.tenant,*identity,pg.ISSUER,'team',uuid4(),4,pg.DIGEST,uuid4())
        query='SELECT bri.xlsx_submit('+','.join(['%s']*len(params))+')'
        with self.connect('postgres') as db:
            db.execute('GRANT EXECUTE ON FUNCTION '+signature+' TO bri_xlsx_submitter')
        try:
            with self.tcp('bri_xlsx_submitter') as db:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(query,params)
            with self.connect('bri_xlsx_submitter') as db:
                self.assertEqual(db.execute(query,params).fetchone()[0]['state'],'creating')
        finally:
            with self.connect('postgres') as db:
                db.execute('REVOKE EXECUTE ON FUNCTION '+signature+' FROM bri_xlsx_submitter')
        with self.tcp('bri_xlsx_submitter') as db:
            self.assertEqual(db.execute('SELECT has_function_privilege(current_user,%s,\'EXECUTE\')',(signature,)).fetchone(),(False,))

    def test_direct_sql_boundary_rejects_role_flags_memberships_ownership_and_private_execute(self):
        def denied():
            with self.tcp('bri_csv_worker') as db:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute("SELECT bri.hosted_next_job('csv')")
        with self.tcp('bri_csv_worker') as db:
            self.assertEqual(db.execute("SELECT bri.hosted_next_job('csv')").fetchone(),(None,))
        with self.connect('postgres') as db:
            db.execute('ALTER ROLE bri_csv_worker INHERIT')
        try: denied()
        finally:
            with self.connect('postgres') as db: db.execute('ALTER ROLE bri_csv_worker NOINHERIT')
        with self.connect('postgres') as db:
            db.execute('CREATE ROLE demo05_unexpected NOLOGIN; GRANT demo05_unexpected TO bri_csv_worker WITH INHERIT FALSE, SET FALSE')
        try: denied()
        finally:
            with self.connect('postgres') as db:
                db.execute('REVOKE demo05_unexpected FROM bri_csv_worker; DROP ROLE demo05_unexpected')
        with self.connect('postgres') as db:
            db.execute('CREATE SCHEMA demo05_worker_owned AUTHORIZATION bri_csv_worker')
        try: denied()
        finally:
            with self.connect('postgres') as db: db.execute('DROP SCHEMA demo05_worker_owned')
        with self.connect('postgres') as db:
            db.execute('GRANT EXECUTE ON FUNCTION bri.csv_claim(uuid,uuid) TO bri_csv_worker')
        try: denied()
        finally:
            with self.connect('postgres') as db: db.execute('REVOKE EXECUTE ON FUNCTION bri.csv_claim(uuid,uuid) FROM bri_csv_worker')
        with self.tcp('bri_csv_worker') as db:
            self.assertEqual(db.execute("SELECT bri.hosted_next_job('csv')").fetchone(),(None,))
            self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.hosted_role(text)','EXECUTE')").fetchone(),(False,))

    def test_explicit_native_catalogue_seed_and_create_no_fallback_or_admin_submission(self):
        pg.MetadataPostgresTests.grant(self,0,'classification:catalogue:manage','root')
        with self.api(catalogue_scope=lambda:self.tcp('bri_classification_catalogue')) as (api,actor,_):
            selection='/v1/knowledge-metadata/catalogue/selection/csv_submit/team'
            self.assertEqual(api.get(selection,headers=actor(2)).json(),[])
            base='/v1/knowledge-metadata/catalogue/admin'
            self.assertEqual(api.get(base,headers=actor(2)).status_code,403)
            empty=api.get(base,headers=actor(0))
            self.assertEqual(empty.status_code,200,empty.text)
            self.assertEqual(empty.json(),[])
            seeded=api.post(base+'/seed',headers=actor(0),json={})
            self.assertEqual(seeded.status_code,204,seeded.text)
            self.assertEqual(api.post(base+'/seed',headers=actor(0),json={}).status_code,204)
            created=api.post(base+'/create',headers=actor(0),json={
                'category_id':'governance','classification_id':'fictional-council','label':'Fictional council','description':None})
            self.assertEqual(created.status_code,204,created.text)
            classes=api.get(selection,headers=actor(2)).json()
            self.assertIn('fictional-council',{x['classification_id'] for x in classes})
            self.assertEqual(api.post(base+'/retire',headers=actor(0),json={'classification_id':'policy'}).status_code,404)
            # Accepted role ceiling is unchanged: admin may manage/review/read,
            # but cannot masquerade as an ordinary source submitter.
            rejected=api.post('/v1/sources/csv',headers={**actor(0),'Content-Type':'text/csv',
                'X-Node-ID':'team','Idempotency-Key':str(uuid4())},content=b'a\nb\n')
            self.assertEqual(rejected.status_code,403,rejected.text)
            with self.tcp('bri_classification_catalogue') as db:
                self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.classification_catalogue_seed(text,uuid,uuid,uuid,text)','EXECUTE')").fetchone(),(False,))

    def test_xlsx_classified_tcp_worker_and_independent_validation_keep_publication_off(self):
        from io import BytesIO
        from openpyxl import Workbook
        from bri.hosted_ingestion.repository import Commands
        from bri.hosted_ingestion.worker import Worker
        self.seed_catalogue()
        book=Workbook(); book.active.append(['Fictional']); book.active.append(['evidence'])
        output=BytesIO(); book.save(output)
        encoded=base64.urlsafe_b64encode(json.dumps(pg.META).encode()).rstrip(b'=').decode()
        with self.api(xlsx_review_scope=lambda:self.tcp('bri_xlsx_reviewer')) as (api,actor,volume):
            selection=api.get('/v1/knowledge-metadata/catalogue/selection/xlsx_submit/team',headers=actor(2))
            self.assertEqual(selection.status_code,200,selection.text)
            headers={**actor(2),'X-Node-ID':'team','Idempotency-Key':str(uuid4()),'X-BRI-Metadata':encoded,
                     'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
            uploaded=api.post('/v1/knowledge-administration/xlsx/uploads',headers=headers,content=output.getvalue())
            self.assertEqual(uploaded.status_code,202,uploaded.text)
            job=uploaded.json()['id']
            with self.connect('bri_migrator') as db:
                db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_xlsx_worker',%s)",(self.tenant,))
            self.assertEqual(Worker(volume,Commands(lambda:self.tcp('bri_xlsx_worker'),'bri_xlsx_worker'),'xlsx').once(),'completed')
            review='/v1/knowledge-metadata/xlsx/review/'+job
            self.assertEqual(api.get(review,headers=actor(2)).status_code,404)
            detail=api.get(review,headers=actor(0))
            self.assertEqual(detail.status_code,200,detail.text)
            self.assertEqual(detail.json(),{'job_id':job,'node_id':'team','proposed_metadata':pg.META})
            queue=api.get('/v1/knowledge/proposals/xlsx?limit=20',headers=actor(0))
            self.assertEqual(queue.status_code,200,queue.text)
            self.assertEqual(queue.json()['items'][0]['id'],'xlsx:'+job)
            command={'action':'approve','request_id':str(uuid4())}
            receipt=api.post(review+'/decision',headers=actor(0),json=command)
            self.assertEqual(receipt.status_code,200,receipt.text)
            self.assertEqual(receipt.json(),{'job_id':job,'decision':'approve','metadata_revision':'1'})
            self.assertEqual(api.post(review+'/decision',headers=actor(0),json=command).json(),receipt.json())
            self.assertEqual(api.get('/v1/knowledge/xlsx/'+job,headers=actor(0)).status_code,404)
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.xlsx_validated_knowledge WHERE tenant_id=%s AND job_id=%s',(self.tenant,UUID(job))).fetchone(),(1,))
                for table in ('xlsx_publication_events','xlsx_record_access','xlsx_version_access'):
                    self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s',(self.tenant,)).fetchone(),(0,))

    def test_independent_csv_metadata_review_uses_native_replay_and_queue_over_tcp(self):
        from bri.hosted_ingestion.repository import Commands
        from bri.hosted_ingestion.worker import Worker
        self.seed_catalogue()
        encoded=base64.urlsafe_b64encode(json.dumps(pg.META).encode()).rstrip(b'=').decode()
        with self.api() as (api,actor,volume):
            headers={**actor(2),'X-Node-ID':'team','Idempotency-Key':str(uuid4()),
                     'Content-Type':'text/csv','X-BRI-Metadata':encoded}
            submitted=api.post('/v1/knowledge-administration/csv/uploads',headers=headers,content=b'a\nb\n')
            self.assertEqual(submitted.status_code,202,submitted.text)
            job=submitted.json()['id']
            with self.connect('bri_migrator') as db:
                db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_csv_worker',%s)",(self.tenant,))
            self.assertEqual(Worker(volume,Commands(lambda:self.tcp('bri_csv_worker'),'bri_csv_worker'),'csv').once(),'completed')
            base='/v1/knowledge-metadata/csv/review/'+job
            self.assertEqual(api.get(base,headers=actor(2)).status_code,404)
            detail=api.get(base,headers=actor(0))
            self.assertEqual(detail.status_code,200,detail.text)
            self.assertEqual(detail.json(),{'job_id':job,'node_id':'team','proposed_metadata':pg.META})
            self.assertEqual(api.request('GET',base,headers=actor(0),content=b'x').status_code,400)
            queue=api.get('/v1/knowledge/proposals/csv?status=proposed&limit=10',headers=actor(0))
            self.assertEqual(queue.status_code,200,queue.text)
            self.assertEqual([x['id'] for x in queue.json()['items']],['csv:'+job])
            evidence=api.get('/v1/knowledge/proposals/csv/csv:'+job+'?offset=0',headers=actor(0))
            self.assertEqual(evidence.status_code,200,evidence.text)
            command={'action':'approve','request_id':str(uuid4()),'metadata':{**pg.META,'title':'Independent decision'}}
            decided=api.post(base+'/decision',headers=actor(0),json=command)
            self.assertEqual(decided.status_code,200,decided.text)
            self.assertEqual(decided.json(),{'job_id':job,'decision':'approve','metadata_revision':'1'})
            self.assertEqual(api.post(base+'/decision',headers=actor(0),json=command).json(),decided.json())
            self.assertEqual(api.get(base,headers=actor(0)).status_code,404)
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.knowledge_record_access WHERE tenant_id=%s',(self.tenant,)).fetchone(),(0,))
                self.assertEqual(db.execute('SELECT count(*) FROM bri.csv_audit_events WHERE tenant_id=%s AND job_id=%s AND event=\'approved\'',(self.tenant,UUID(job))).fetchone(),(1,))

    def test_metadata_csv_upload_and_catalogue_use_compound_reservation_over_tcp(self):
        self.seed_catalogue()
        encoded=lambda m:base64.urlsafe_b64encode(json.dumps(m).encode()).rstrip(b'=').decode()
        with self.api() as (api,actor,volume):
            catalogue=api.get('/v1/knowledge-metadata/catalogue/selection/csv_submit/team',headers=actor(2))
            self.assertEqual(catalogue.status_code,200,catalogue.text)
            self.assertEqual({x['classification_id'] for x in catalogue.json()},{'policy','manual'})
            headers={**actor(2),'X-Node-ID':'team','Idempotency-Key':str(uuid4()),
                     'Content-Type':'text/csv','X-BRI-Metadata':encoded(pg.META)}
            route='/v1/knowledge-administration/csv/uploads'
            response=api.post(route,headers=headers,content=b'a\nb\n')
            self.assertEqual(response.status_code,202,response.text)
            receipt=response.json()
            self.assertEqual(receipt['state'],'ready')
            self.assertEqual(api.post(route,headers=headers,content=b'a\nb\n').json(),receipt)
            self.assertEqual(api.post(route,headers={**headers,'X-BRI-Metadata':encoded({**pg.META,'title':'Changed'})},content=b'a\nb\n').status_code,409)
            self.assertEqual(api.post(route,headers={k:v for k,v in headers.items() if k!='X-BRI-Metadata'},content=b'a\nb\n').status_code,422)
            self.assertEqual(api.get('/v1/knowledge-metadata/catalogue/selection/csv_submit/foreign',headers=actor(2)).status_code,403)
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.knowledge_metadata_initial WHERE tenant_id=%s AND job_id=%s',
                    (self.tenant,UUID(receipt['id']))).fetchone(),(1,))
            with self.tcp('bri_csv_intake') as db:
                self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.csv_submit_metadata_v1(text,uuid,uuid,text,text,uuid,text,integer,uuid,jsonb)','EXECUTE')").fetchone(),(False,))
