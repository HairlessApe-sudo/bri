"""Read-only verification of the DEMO-09 recovery evidence. No database or network access.

  PYTHONPATH=.:src python -m scripts.demo09.verify_recovery_evidence \
      ~/.local/state/bri-demo09-recovery-20261210T111618Z

Checks: private file modes; application-only archive scope bound by both receipt and
archive record; archive checksum recomputed and equal in backup.json and recovery.json;
isolated restore recorded; project ref; ledger in both records identical to the
33-entry accepted baseline (architecture/demo04-migration-manifest.json).
"""
import hashlib
import json
import stat
import sys
from pathlib import Path

from scripts.demo05.operations.recovery import validate_archive_scope
from scripts.demo05.operations.rollout import PROJECT

ROOT = Path(__file__).resolve().parents[2]


def verify(folder: Path) -> list[str]:
    passed = []
    files = {name: folder / name for name in ('backup.json', 'recovery.json', 'backup.dump')}
    for name, path in files.items():
        mode = path.stat().st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise SystemExit(f'FAIL {name}: missing or not private (mode {oct(mode & 0o777)})')
    passed.append('evidence files present and private (no group/other access)')
    backup = json.loads(files['backup.json'].read_text())
    receipt = json.loads(files['recovery.json'].read_text())
    validate_archive_scope(backup, receipt)
    passed.append('application-only archive scope, no external dependencies, receipt bound to archive')
    digest = hashlib.sha256()
    with files['backup.dump'].open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    actual = digest.hexdigest()
    if not (actual == backup['dump_sha256'] == receipt['backup_sha256']):
        raise SystemExit('FAIL archive checksum does not match backup.json/recovery.json')
    passed.append(f'archive checksum {actual[:12]}…{actual[-4:]} matches both records')
    if receipt.get('isolated_restore') is not True:
        raise SystemExit('FAIL recovery receipt does not record an isolated restore')
    passed.append('isolated restore recorded')
    if backup.get('project_ref') != PROJECT:
        raise SystemExit('FAIL archive is not from the BRI project')
    passed.append(f'project {PROJECT}')
    expected = [{'version': r['version'], 'checksum': r['sha256']}
                for r in json.loads((ROOT / 'architecture/demo04-migration-manifest.json').read_text())['baseline']]
    for label, ledger in (('archive', backup['ledger']), ('restore', receipt['ledger'])):
        if ledger != expected:
            raise SystemExit(f'FAIL {label} ledger differs from the accepted {len(expected)}-entry baseline')
    passed.append(f'archive and restore ledgers equal the accepted {len(expected)}-entry baseline')
    return passed


if __name__ == '__main__':
    for line in verify(Path(sys.argv[1]).expanduser()):
        print('PASS', line)
    print('Recovery evidence verified (read-only).')
