"""Private same-service POSIX volume, never a web-served directory.

Reuses the accepted immutable quarantine byte/digest contracts unchanged.
All API/worker access must use these adapters to fence staging cleanup.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import stat
import time

from bri.ingestion.csv_intake import LocalCsvQuarantine
from bri.ingestion.xlsx_intake import LocalXlsxQuarantine


class _LockedStore:
    def __init__(self, volume, store):
        self._volume, self._store = volume, store

    def install(self, *args):
        with self._volume.lock():
            return self._store.install(*args)

    def read_verified(self, *args):
        with self._volume.lock():
            return self._store.read_verified(*args)


class PrivateVolume:
    """Requires already provisioned owner-private root/csv and root/xlsx.

    Operator must separately verify this is a persistent mounted volume,
    approve costs, one service/replica, backup and retention. A directory
    cannot establish Railway persistence. This class never provisions it.
    """
    def __init__(self, root: Path, *, approved: bool):
        root = Path(root)
        if approved is not True or not root.is_absolute() or root.resolve(strict=True) != root:
            raise ValueError('Approved private mounted volume required')
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError('Owner-private mounted volume required')
        self.root, self._identity = root, (info.st_dev, info.st_ino)
        try:
            csv = LocalCsvQuarantine(root / 'csv', excluded_roots=(root / 'xlsx',))
            xlsx = LocalXlsxQuarantine(root / 'xlsx', excluded_roots=(root / 'csv',))
        except ValueError:
            raise ValueError('Preprovisioned private format directories required') from None
        self.csv, self.xlsx = _LockedStore(self, csv), _LockedStore(self, xlsx)

    @contextmanager
    def lock(self, *, exclusive=False, name='.storage.lock', nonblocking=False):
        if name not in ('.storage.lock', '.worker.lock'):
            raise ValueError('Invalid volume lock')
        root = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fd = None
        try:
            info = os.fstat(root)
            if ((info.st_dev, info.st_ino) != self._identity or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700):
                raise ValueError('Private volume changed')
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=root)
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise ValueError('Invalid private volume lock')
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
                        | (fcntl.LOCK_NB if nonblocking else 0))
            yield
        finally:
            if fd is not None:
                os.close(fd)
            os.close(root)

    def cleanup_staging(self, *, limit=20, minimum_age_seconds=86400):
        """Remove only old .pending-<32hex> files; NEVER delete originals.

        Exclusive storage lock prevents live publishers being mistaken for
        orphans. At most 1000 directory entries inspected per invocation;
        bounded best-effort progress is not an exhaustive orphan inventory.
        Original reservations/objects remain immutable for reconciliation.
        """
        if (type(limit) is not int or not 1 <= limit <= 100
                or type(minimum_age_seconds) is not int or minimum_age_seconds < 86400):
            raise ValueError('Invalid cleanup bounds')
        removed = inspected = 0
        cutoff = time.time() - minimum_age_seconds
        with self.lock(exclusive=True):
            for fmt in ('csv', 'xlsx'):
                adapter = getattr(self, fmt)._store
                with adapter._open_dir(self.root / fmt) if fmt == 'csv' else adapter._open_root() as root:
                    with os.scandir(root) as namespaces:
                        for entry in namespaces:
                            inspected += 1
                            if inspected > 1000 or removed == limit:
                                return removed
                            if not re.fullmatch('[0-9a-f]{64}', entry.name) or not entry.is_dir(follow_symlinks=False):
                                continue
                            ns = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
                            try:
                                info = os.fstat(ns)
                                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                                    continue
                                with os.scandir(ns) as entries:
                                    for item in entries:
                                        inspected += 1
                                        if inspected > 1000 or removed == limit:
                                            return removed
                                        if not re.fullmatch(r'\.pending-[0-9a-f]{32}', item.name):
                                            continue
                                        info = item.stat(follow_symlinks=False)
                                        if (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                                                and info.st_nlink == 1 and info.st_mtime < cutoff):
                                            os.unlink(item.name, dir_fd=ns)
                                            os.fsync(ns)
                                            removed += 1
                            finally:
                                os.close(ns)
        return removed
