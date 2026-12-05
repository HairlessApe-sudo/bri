"""New 47-row focused qualification, never the historical 13-test suite."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from dataclasses import replace
from hashlib import sha256
from scripts.demo05.operations.rollout import ROOT, build_plan, ledger_digest
import test_demo05_operations_postgres as existing

@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'),'requires new private socket cluster')
class HostedOperationalSQL(existing.OperationalSQL):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with cls.local('postgres') as db:
            # Fixture-only prerequisites, not migration role provisioning.
            for name in ('bri_csv_intake','bri_csv_worker','bri_xlsx_submitter','bri_xlsx_worker',
                         'bri_classification_catalogue','bri_csv_reader','bri_xlsx_reader','bri_xlsx_reviewer'):
                db.execute(f'CREATE ROLE {name} LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS')

    def functions(self, db):
        return {oid:(definition,acl,owner) for oid,definition,acl,owner in db.execute("SELECT oid,pg_get_functiondef(oid),proacl::text,proowner FROM pg_proc WHERE pronamespace='bri'::regnamespace").fetchall()}

    def invariants(self, db):
        return dict(roles=db.execute('SELECT oid,rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolconnlimit,rolbypassrls FROM pg_roles ORDER BY oid').fetchall(),
                    memberships=db.execute('SELECT * FROM pg_auth_members ORDER BY roleid,member').fetchall(),
                    rls=db.execute("SELECT oid,relrowsecurity,relforcerowsecurity,relacl::text FROM pg_class WHERE relnamespace='bri'::regnamespace ORDER BY oid").fetchall(),
                    policies=db.execute("SELECT * FROM pg_policy ORDER BY oid").fetchall())

    def onboard_and_recover(self, actual):
        import psycopg
        ext = json.loads((ROOT/'scripts/demo05/hosted-extension.json').read_text())
        predecessor = (ROOT/ext['append'][0]['path']).read_text()
        with self.local('postgres') as db:
            before = self.functions(db)
            metadata = self.invariants(db)
            # Old 0048 must reject the new boundary without its compatibility predecessor.
            with db.transaction(force_rollback=True):
                db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)',(ext['append'][1]['version'],ext['append'][1]['sha256']))
                self.assertFalse(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
            # Exact-preflight refuses even one changed historical pin.
            with self.assertRaises(psycopg.Error):
                with db.transaction():
                    db.execute("UPDATE bri.schema_migrations SET checksum=repeat('0',64) WHERE version='0048_demo04_ingestion_compatibility'")
                    db.execute(predecessor)
        with tempfile.TemporaryDirectory(prefix='demo05-extension-') as td:
            first = Path(td)/'predecessor.json'
            first.write_text(json.dumps(dict(ext,append=ext['append'][:1])))
            self.apply_cli(actual,first)
            with self.local('postgres') as db:
                middle = self.functions(db)
                self.assertEqual(self.invariants(db),metadata)
                changed = [oid for oid in before if before[oid] != middle[oid]]
                prefix_oid = db.execute("SELECT 'bri.am7_prefix_matches(boolean)'::regprocedure::oid").fetchone()[0]
                self.assertEqual(changed,[prefix_oid])
                self.assertEqual(before[prefix_oid][1:],middle[prefix_oid][1:])
                ledger46 = [dict(version=v,checksum=c) for v,c in db.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()]
                self.assertEqual(len(ledger46),46)
                self.assertTrue(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
                self.assert_prefix_negatives(db,actual,ext)
            self.apply_cli(ledger46,ROOT/'scripts/demo05/hosted-extension.json')
        with self.local('postgres') as db:
            ledger47 = [dict(version=v,checksum=c) for v,c in db.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()]
            self.assertEqual(len(ledger47),47)
            self.assertEqual(build_plan(json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text()),ledger47,ext)['pending'],[])
            self.assertTrue(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
            self.assert_prefix_negatives(db,actual,ext)
            current = self.functions(db)
            for oid in before:
                if oid != prefix_oid:
                    self.assertEqual(before[oid],current[oid])
        self.signed_rollout_binding(ledger47,actual)
        super().onboard_and_recover(ledger47)

    def assert_prefix_negatives(self, db, original, ext):
        for row in original:
            with db.transaction(force_rollback=True):
                db.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s',('0'*64,row['version']))
                self.assertFalse(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0],row['version'])
        with db.transaction(force_rollback=True):
            db.execute("INSERT INTO bri.schema_migrations(version,checksum) VALUES ('0050_unknown',repeat('1',64))")
            self.assertFalse(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
        with db.transaction(force_rollback=True):
            db.execute("DELETE FROM bri.schema_migrations WHERE version=%s",(ext['append'][0]['version'],))
            self.assertFalse(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
        if len(db.execute('SELECT version FROM bri.schema_migrations').fetchall()) == 47:
            with db.transaction(force_rollback=True):
                db.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s',('0'*64,ext['append'][1]['version']))
                self.assertFalse(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])

    def signed_rollout_binding(self, full, stale):
        # Reuse the accepted AM8 signature verifier, not a new live attestation scheme.
        import httpx
        import test_authentication as auth
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        reference = Path('/home/black/.local/share/bri-dev-02-am8')
        import sys
        # Load the read-only supplemental modules without replacing repository scripts.db.
        from scripts import db as scripts_db
        original_paths = list(scripts_db.__path__)
        try:
            scripts_db.__path__.append(str(reference/'scripts/db'))
            from scripts.db import am8_appointment as accepted
            key = Ed25519PrivateKey.generate()
            # Accepted custody reader fingerprints the actual full47 cloned ledger,
            # including socket/database/role identity, not merely a caller-supplied hash.
            from uuid import uuid4
            from psycopg import sql
            database = 'synthetic_'+uuid4().hex
            with self.local('postgres',autocommit=True) as db:
                socket = Path(db.info.host)
                db.execute(sql.SQL('CREATE DATABASE {} TEMPLATE postgres').format(sql.Identifier(database)))
            try:
                infrastructure,rollout = accepted.FixtureCustody(socket,database).fingerprints()
            finally:
                with self.local('postgres',autocommit=True) as db:
                    db.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))
            self.assertEqual(rollout,sha256(b'BRI-AM8/fixture-rollout\n'+accepted._json([(r['version'],r['checksum']) for r in full])).hexdigest())
            stale_rollout = sha256(b'BRI-AM8/fixture-rollout\n'+accepted._json([(r['version'],r['checksum']) for r in stale])).hexdigest()
            policy = accepted.FixturePolicy('fixture-org','fixture-owner',auth.USER_ID,infrastructure,rollout,key.public_key())
            def management(req):
                if req.url.path == '/v1/profile': return httpx.Response(200,json={'gotrue_id':'fixture-owner'})
                if req.url.path.startswith('/v1/projects/'): return httpx.Response(200,json={'ref':accepted.PROJECT,'organization_slug':'fixture-org'})
                return httpx.Response(200,json=[{'user_id':'fixture-owner','role_name':'Owner'}])
            for use_stale in (False,True):
                ceremony = accepted.FixtureCeremony(policy,httpx.MockTransport(management))
                request = ceremony.challenge(auth.make_token(),httpx.MockTransport(auth.auth_server_response))
                approved_request = replace(request,rollout_sha256=stale_rollout) if use_stale else request
                approval = accepted.OwnerApproval(approved_request,accepted.INTENT,int(time.time()),int(time.time()))
                signature = key.sign(approval.canonical())
                if use_stale:
                    with self.assertRaises(accepted.Denied): ceremony.authorize(approval,signature)
                else:
                    self.assertEqual(ceremony.authorize(approval,signature),sha256(approval.canonical()+signature).digest())
        finally:
            scripts_db.__path__[:] = original_paths
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone()[0],0)
