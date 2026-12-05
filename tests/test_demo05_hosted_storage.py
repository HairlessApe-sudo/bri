"""Synthetic private-volume tests: no hosted resources or credentials."""
import os
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def volume(self):
        from bri.hosted_ingestion.storage import PrivateVolume
        for name in ('csv', 'xlsx'):
            (self.root / name).mkdir(mode=0o700)
        return PrivateVolume(self.root, approved=True)

    def test_requires_explicit_approval_and_never_creates_roots(self):
        from bri.hosted_ingestion.storage import PrivateVolume
        with self.assertRaises(ValueError):
            PrivateVolume(self.root, approved=False)
        with self.assertRaises(ValueError):
            PrivateVolume(self.root, approved=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_exact_bytes_no_overwrite_and_tenant_isolation(self):
        from bri.ingestion.csv_intake import CsvIntakeError
        v = self.volume()
        key = str(uuid4())
        raw = b'field\nfictional\n'
        receipt = v.csv.install('opaque:tenant/one', key, raw)
        self.assertEqual(v.csv.install('opaque:tenant/one', key, raw), receipt)
        self.assertEqual(v.csv.read_verified('opaque:tenant/one', key, sha256(raw).hexdigest(), len(raw)), raw)
        with self.assertRaises(CsvIntakeError):
            v.csv.install('opaque:tenant/one', key, b'different')
        with self.assertRaises(CsvIntakeError):
            v.csv.read_verified('other', key, sha256(raw).hexdigest(), len(raw))
        self.assertFalse(any('tenant' in str(p.relative_to(self.root)) for p in self.root.rglob('*')))

    def test_root_privacy_is_rechecked_after_startup(self):
        v=self.volume()
        key=str(uuid4())
        raw=b'a\nb\n'
        v.csv.install('tenant',key,raw)
        self.root.chmod(0o755)
        try:
            with self.assertRaises(ValueError):
                v.csv.read_verified('tenant',key,sha256(raw).hexdigest(),len(raw))
        finally:
            self.root.chmod(0o700)

    def test_cleanup_removes_only_bounded_old_staging_not_originals(self):
        v = self.volume()
        key = str(uuid4())
        v.csv.install('tenant', key, b'a\nb\n')
        namespace = next((self.root / 'csv').iterdir())
        old = namespace / ('.pending-' + 'a' * 32)
        old.write_bytes(b'old')
        os.utime(old, (1, 1))
        fresh = namespace / ('.pending-' + 'b' * 32)
        fresh.write_bytes(b'fresh')
        unrelated = namespace / '.pending-not-a-key'
        unrelated.write_bytes(b'keep')
        self.assertEqual(v.cleanup_staging(limit=1, minimum_age_seconds=86400), 1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and unrelated.exists() and (namespace / key).exists())
        with self.assertRaises(ValueError):
            v.cleanup_staging(limit=101, minimum_age_seconds=86400)
        with self.assertRaises(ValueError):
            v.cleanup_staging(limit=1, minimum_age_seconds=1)
