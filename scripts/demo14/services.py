"""Resolve and (optionally) configure the private libpq services used by DEMO-14 commissioning.

Never prints a password or connection string. Usage (WSL, Owner):
  python services.py resolve   SERVICE_FILE OWNER_SERVICE      -> prints the migrator service name
  python services.py configure SERVICE_FILE OWNER_SERVICE NAME [--apply]   (cwd: qualified worktree, PYTHONPATH=.:src)

`configure` reuses the existing qualified `bri_migrator` login: it copies its password from the existing
private BRI/.env.local (BRI_MIGRATION_ROLE_DATABASE_URL) into the existing private passfile of the owner
service and adds one service section that mirrors the owner service's endpoint and TLS settings with the
migrator user. No role, grant or password change. Without --apply it only shows what it would add.
"""
from __future__ import annotations

import configparser
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
if (ROOT / 'scripts/demo05/operations').is_dir():  # repository checkout; otherwise use PYTHONPATH
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from scripts.demo05.operations.execution import private_file, service_environment  # noqa: E402
from scripts.demo05.operations.rollout import PROJECT  # noqa: E402

DIRECT = f'db.{PROJECT}.supabase.co'
POOLER = 'aws-1-eu-west-1.pooler.supabase.com'
ENV_LOCAL = Path('/mnt/c/Users/black/Documents/BRS/BRI/.env.local')


class ServiceError(RuntimeError):
    pass


def _load(path: Path) -> configparser.ConfigParser:
    private_file(path)
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str  # libpq keys are case-sensitive lower-case; keep exactly what is written
    config.read(path)
    return config


def migrator_user(host: str) -> str:
    return 'bri_migrator' if host == DIRECT else f'bri_migrator.{PROJECT}'


def resolve(service_file: Path, owner: str) -> str:
    """Exactly one section whose host/user pair is the qualified migrator identity for this project."""
    config = _load(service_file)
    if owner not in config:
        raise ServiceError(f'owner service {owner!r} not found')
    candidates, others = [], []
    for name in config.sections():
        section = config[name]
        host, user = section.get('host', ''), section.get('user', '')
        if user.split('.', 1)[0] == 'bri_migrator':
            (candidates if host in (DIRECT, POOLER) and user == migrator_user(host) else others).append(name)
    if others:
        raise ServiceError('migrator sections with a wrong project or host: ' + ', '.join(sorted(others)))
    explicit = os.environ.get('BRI_MIGRATOR_SERVICE')
    if explicit:
        if explicit not in candidates:
            raise ServiceError(f'BRI_MIGRATOR_SERVICE={explicit!r} is not a qualified migrator service')
        candidates = [explicit]
    if len(candidates) != 1:
        listing = ', '.join(f"[{n}] user={config[n].get('user', '')}" for n in config.sections()) or 'no sections'
        raise ServiceError(f'expected exactly one bri_migrator service, found {len(candidates)} ({listing}); '
                           + ('set BRI_MIGRATOR_SERVICE to choose one' if candidates else
                              'configure the migrator service first (services.py configure SERVICE_FILE OWNER NAME)'))
    service_environment(service_file, owner, 'postgres')
    service_environment(service_file, candidates[0], 'bri_migrator')
    return candidates[0]


def _escape(value: str) -> str:
    return value.replace('\\', '\\\\').replace(':', '\\:')


def _env_password(env_local: Path) -> tuple[str, str]:
    for line in env_local.read_text().splitlines():
        if line.startswith('BRI_MIGRATION_ROLE_DATABASE_URL='):
            url = urlsplit(line.split('=', 1)[1].strip().strip('"').strip("'"))
            user, password = unquote(url.username or ''), unquote(url.password or '')
            if user not in ('bri_migrator', f'bri_migrator.{PROJECT}') or url.hostname not in (DIRECT, POOLER) or not password:
                raise ServiceError('BRI_MIGRATION_ROLE_DATABASE_URL is not the qualified migrator identity')
            return user, password
    raise ServiceError('BRI_MIGRATION_ROLE_DATABASE_URL not found in .env.local')


def configure(service_file: Path, owner: str, name: str, apply: bool, env_local: Path = ENV_LOCAL) -> list[str]:
    config = _load(service_file)
    if owner not in config:
        raise ServiceError(f'owner service {owner!r} not found')
    if name in config:
        raise ServiceError(f'service {name!r} already exists')
    if any(config[s].get('user', '').split('.', 1)[0] == 'bri_migrator' for s in config.sections()):
        raise ServiceError('a bri_migrator service already exists; use resolve')
    service_environment(service_file, owner, 'postgres')  # the template must itself be valid
    source = config[owner]
    host, port = source['host'], source['port']
    if 'passfile' not in source:
        raise ServiceError('owner service has no private passfile to extend')
    passfile = Path(source['passfile']); private_file(passfile)
    user = migrator_user(host)
    _, password = _env_password(env_local)
    prefix = f'{_escape(host)}:{port}:postgres:{_escape(user)}:'
    if any(line.startswith(prefix) for line in passfile.read_text().splitlines()):
        raise ServiceError('the passfile already has an entry for this migrator user')
    section = {k: source[k] for k in ('host', 'port', 'dbname', 'sslmode', 'sslrootcert', 'passfile')}
    section['user'] = user
    shown = [f'[{name}]'] + [f'{k}={v}' for k, v in section.items()] + \
            [f'passfile: add one entry for {host}:{port}:postgres:{user} (password not shown)']
    if not apply:
        return ['DRY RUN — nothing written'] + shown
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    for path in (service_file, passfile):
        backup = path.with_name(path.name + f'.before-demo14-{stamp}')
        shutil.copy2(path, backup); os.chmod(backup, 0o600)
    _atomic_append(passfile, prefix + _escape(password) + '\n')
    _atomic_append(service_file, '\n[' + name + ']\n' + ''.join(f'{k}={v}\n' for k, v in section.items()))
    service_environment(service_file, name, 'bri_migrator')
    return ['APPLIED (backups *.before-demo14-' + stamp + ')'] + shown


def _atomic_append(path: Path, text: str) -> None:
    content = path.read_text()
    if content and not content.endswith('\n'):
        content += '\n'
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name + '.')
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(content + text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 3 and argv[0] == 'resolve':
            print(resolve(Path(argv[1]), argv[2]))
            return 0
        if len(argv) in (4, 5) and argv[0] == 'configure' and argv[4:] in ([], ['--apply']):
            print('\n'.join(configure(Path(argv[1]), argv[2], argv[3], argv[4:] == ['--apply'])))
            return 0
        print(__doc__, file=sys.stderr)
        return 2
    except (ServiceError, ValueError, KeyError, OSError) as exc:
        print(f'STOP: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
