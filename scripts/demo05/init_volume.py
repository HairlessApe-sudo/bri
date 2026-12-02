#!/usr/bin/env python3
"""One-shot, empty-volume ceremony. No application or network imports."""
import os
import re
import fcntl
import json
import stat
import sys

LOCK = '.demo05-init.lock'
RECEIPT = '.demo05-init.receipt.json'
FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
SAFE_ENV = set('PATH HOME HOSTNAME LANG LC_ALL LC_CTYPE PYTHON_VERSION PYTHON_SHA256 PYTHONUNBUFFERED PYTHONDONTWRITEBYTECODE RAILWAY_PROJECT_ID RAILWAY_PROJECT_NAME RAILWAY_SERVICE_ID RAILWAY_SERVICE_NAME RAILWAY_ENVIRONMENT_ID RAILWAY_ENVIRONMENT_NAME RAILWAY_DEPLOYMENT_ID RAILWAY_REPLICA_ID RAILWAY_REPLICA_REGION RAILWAY_SNAPSHOT_ID RAILWAY_VOLUME_NAME RAILWAY_VOLUME_MOUNT_PATH RAILWAY_RUN_UID RAILWAY_PRIVATE_DOMAIN RAILWAY_PUBLIC_DOMAIN RAILWAY_STATIC_URL PORT DEMO05_VOLUME_INIT_APPROVAL'.split())


class Refusal(Exception):
    pass


def approval(env):
    keys = ('RAILWAY_PROJECT_ID', 'RAILWAY_ENVIRONMENT_ID', 'RAILWAY_SERVICE_ID', 'RAILWAY_VOLUME_NAME',
            'RAILWAY_VOLUME_MOUNT_PATH')
    values = tuple(env.get(k, '') for k in keys)
    if any(not re.fullmatch(r'[A-Za-z0-9_-]+', v) for v in values[:4]):
        raise Refusal('missing/invalid provider identity')
    mount = values[4]
    if not re.fullmatch(r'/[A-Za-z0-9_-]+', mount):
        raise Refusal('mount must be one absolute root child')
    exact = '/'.join(values[:4]) + ':' + mount + ':EMPTY:10001:0700'
    if env.get('DEMO05_VOLUME_INIT_APPROVAL') != exact:
        raise Refusal('exact Owner approval binding required')
    return values


def require(ok, message):
    if not ok:
        raise Refusal(message)


def identity(fd):
    s = os.fstat(fd)
    with open(f'/proc/self/fdinfo/{fd}', encoding='ascii') as f:
        mid = next(line.split()[1] for line in f if line.startswith('mnt_id:'))
    return s.st_dev, s.st_ino, mid


def mounted(fd, path):
    ident = identity(fd)
    with open('/proc/self/mountinfo', encoding='ascii') as f:
        rows = [line.split() for line in f]
    require(any(r[0] == ident[2] and r[4] == path for r in rows), 'not exact mount root')
    return ident


def metadata(fd, uid, mode, directory):
    s = os.fstat(fd)
    require((stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))
            and s.st_uid == uid and s.st_gid == uid
            and stat.S_IMODE(s.st_mode) == mode
            and (directory or s.st_nlink == 1), 'ownership/type/mode/link mismatch')


def verify(fd, expected, lock_inode):
    require(set(os.listdir(fd)) == {LOCK, RECEIPT, 'csv', 'xlsx'}, 'unknown or partial state')
    metadata(fd, 10001, 0o700, True)
    for name in ('csv', 'xlsx'):
        child = os.open(name, FLAGS | os.O_DIRECTORY, dir_fd=fd)
        try:
            metadata(child, 10001, 0o700, True)
            require(not os.listdir(child), 'existing application data; initializer retired')
            require(os.fstat(child).st_dev == os.fstat(fd).st_dev and identity(child)[2] == identity(fd)[2], 'nested mount denied')
        finally:
            os.close(child)
    for name in (LOCK, RECEIPT):
        child = os.open(name, FLAGS | os.O_NONBLOCK, dir_fd=fd)
        try:
            metadata(child, 0, 0o600, False)
            if name == LOCK:
                require(os.fstat(child).st_ino == lock_inode and os.fstat(child).st_size == 0, 'lock replaced')
            else:
                require(os.fstat(child).st_size == len(expected) and os.read(child, len(expected) + 1) == expected,
                        'receipt mismatch; manual reconciliation required')
        finally:
            os.close(child)


def initialize(env):
    require(os.getuid() == 0 and os.geteuid() == 0, 'actual root required')
    require(not (set(env) - SAFE_ENV), 'unapproved environment variable; no credentials permitted')
    require(env.get('RAILWAY_RUN_UID') == '0', 'temporary root override required')
    binding = approval(env)
    path = binding[4]
    fd = os.open(path, FLAGS | os.O_DIRECTORY)
    lock = None
    try:
        ident = mounted(fd, path)
        # Identity excludes per-deployment mount ID; device/inode must remain exact.
        expected = (json.dumps(dict(version=1, project=binding[0], environment=binding[1], service=binding[2],
                    volume=binding[3], mount=path, device=ident[0], inode=ident[1],
                    uid=10001, gid=10001, mode='0700', directories=['csv', 'xlsx']),
                    sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')
        entries = set(os.listdir(fd))
        replay = bool(entries)
        if replay:
            require(entries == {LOCK, RECEIPT, 'csv', 'xlsx'}, 'not empty or interrupted; STOP for reconciliation')
            lock = os.open(LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=fd)
        else:
            s = os.fstat(fd)
            require(s.st_uid == 0 and s.st_gid == 0, 'fresh mount not root owned')
            os.fchmod(fd, 0o700)
            require(not os.listdir(fd), 'concurrent writer detected')
            lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
        metadata(lock, 0, 0o600, False)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_inode = os.fstat(lock).st_ino
        if not replay:
            require(set(os.listdir(fd)) == {LOCK}, 'concurrent writer detected')
            for name in ('csv', 'xlsx'):
                os.mkdir(name, 0o700, dir_fd=fd)
                child = os.open(name, FLAGS | os.O_DIRECTORY, dir_fd=fd)
                try:
                    require(not os.listdir(child), 'concurrent child data')
                    os.fchmod(child, 0o700)
                    os.fchown(child, 10001, 10001)
                    os.fsync(child)
                finally:
                    os.close(child)
            receipt = os.open(RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
            try:
                require(os.write(receipt, expected) == len(expected), 'short receipt write')
                os.fsync(receipt)
            finally:
                os.close(receipt)
            os.fsync(fd)
            os.fchown(fd, 10001, 10001)
            os.fsync(fd)
        verify(fd, expected, lock_inode)
        # Re-open pathname: refuse moved/replaced/unmounted target before success.
        other = os.open(path, FLAGS | os.O_DIRECTORY)
        try:
            require(mounted(other, path) == ident, 'mount identity changed')
        finally:
            os.close(other)
        return expected.decode('ascii').strip()
    finally:
        if lock is not None:
            os.close(lock)
        os.close(fd)


if __name__ == '__main__':
    try:
        print(initialize(dict(os.environ)))
    except (Refusal, OSError, StopIteration, ValueError):
        print('REFUSED: STOP; inspect exact target and reconcile manually; no automatic cleanup/retry.', file=sys.stderr)
        sys.exit(1)
