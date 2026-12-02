"""Private qualification of an unapplied append-only compatibility proposal."""
import json
import os
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import test_privileged_approvals_pg as fixtures

ROOT = Path(__file__).resolve().parents[1]
SUCCESSOR = ROOT / 'scripts/demo04/migrations/0048_demo04_ingestion_compatibility.sql'


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires private PostgreSQL 16')
class MigrationCompatibilityPostgresTests(unittest.TestCase):
    connect = classmethod(fixtures.ApprovalDatabase.connect.__func__)

    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, BRI_APPROVAL_PG_BIN=os.environ['BRI_TEST_PG_BIN']):
            fixtures.ApprovalDatabase.setUpClass.__func__(cls)

    def test_exact_pins_allow_only_recoverable_lane_and_preserve_installed_baseline(self):
        self.assertTrue(SUCCESSOR.is_file(), 'Missing append-only compatibility proposal')
        manifest = json.loads((ROOT / 'architecture/demo04-migration-manifest.json').read_text())
        # Only the ephemeral fixture ledger is varied, and all test changes roll
        # back. No SQL or connection targets an existing development database.
        with self.connect('bri_migrator') as db:
            try:
                db.execute("DELETE FROM bri.schema_migrations WHERE version >= '0030'")
                for row in manifest['baseline']:
                    if row['version'] >= '0044':
                        db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)',
                                   (row['version'], row['sha256']))
                db.execute("""CREATE FUNCTION bri.am7_prefix_matches(installed boolean) RETURNS boolean
                    LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
                    SELECT count(*) FILTER (WHERE version='0044_account_bootstrap')=installed::int
                      AND count(*) FILTER (WHERE checksum IS NOT NULL)=count(*)
                      AND CASE WHEN installed THEN coalesce(array_agg(version ORDER BY version COLLATE "C")
                        FILTER (WHERE version COLLATE "C">='0044') IN (
                        ARRAY['0044_account_bootstrap','0045_am7_admin_lifecycle'],
                        ARRAY['0044_account_bootstrap','0045_am7_admin_lifecycle','0046_account_mfa_reset'],
                        ARRAY['0044_account_bootstrap','0045_am7_admin_lifecycle','0046_account_mfa_reset','0047_platform_workspace_status']),false)
                        ELSE count(*) FILTER (WHERE version COLLATE "C">='0044')=0 END
                      AND encode(sha256(convert_to(string_agg(version||':'||checksum,E'\\n' ORDER BY version COLLATE "C")
                          FILTER (WHERE version COLLATE "C"<'0044'),'UTF8')),'hex')=
                        '0409ebd96629ec2d7d448e44469e32c513b0f7296a8ed3d4df0325dc30655bf0'
                    FROM bri.schema_migrations $$""")
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (True,))
                first = manifest['lane'][0]
                db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)', (first['version'],first['sha256']))
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
                db.execute('DELETE FROM bri.schema_migrations WHERE version=%s', (first['version'],))
                db.execute(SUCCESSOR.read_text())
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
                db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)',
                           (SUCCESSOR.stem, sha256(SUCCESSOR.read_bytes()).hexdigest()))
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (True,))
                for row in manifest['lane']:
                    db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)', (row['version'], row['sha256']))
                    self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (True,))
                db.execute("INSERT INTO bri.schema_migrations(version,checksum) VALUES ('0041_forbidden',repeat('1',64))")
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
                db.execute("DELETE FROM bri.schema_migrations WHERE version='0041_forbidden'")
                db.execute("UPDATE bri.schema_migrations SET checksum=repeat('0',64) WHERE version='0044_account_bootstrap'")
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
                base = next(row for row in manifest['baseline'] if row['version']=='0044_account_bootstrap')
                db.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s', (base['sha256'],base['version']))
                db.execute("UPDATE bri.schema_migrations SET checksum=repeat('0',64) WHERE version='0030_governed_csv_intake'")
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
                row = manifest['lane'][0]
                db.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s', (row['sha256'],row['version']))
                db.execute("DELETE FROM bri.schema_migrations WHERE version='0031_csv_review_workspace'")
                self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(), (False,))
            finally:
                db.rollback()
