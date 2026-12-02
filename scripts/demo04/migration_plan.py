#!/usr/bin/env python3
"""Offline, pinned migration-lane inspection. No credentials, DB or apply mode."""
from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path


def verify_sources(manifest: dict, root: Path, supplemental: Path) -> None:
    """Verify every pinned file, including the separately accepted identity SQL."""
    for row in manifest['baseline'] + manifest.get('prerequisites', []) + manifest['lane']:
        base = supplemental if row.get('source') == 'supplemental-reference' else root
        relative = Path(row['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Unsafe manifest path')
        try:
            raw = (base / relative).read_bytes()
        except OSError:
            raise ValueError('Missing pinned migration source') from None
        if sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Migration source checksum mismatch')


def load_manifest(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def plan_ledger(manifest: dict, ledger: list[dict]) -> dict:
    """An exact baseline is informational, never an authorization to mutate."""
    lane = manifest['lane']
    baseline = manifest['baseline']
    prerequisites = manifest.get('prerequisites', [])
    expected = {row['version']: row['sha256'] for row in baseline + prerequisites + lane}
    if not isinstance(ledger, list):
        raise ValueError('Ledger must be a row array')
    recorded = {}
    for row in ledger:
        if not isinstance(row, dict) or set(row) != {'version', 'checksum'}:
            raise ValueError('Exact ledger row shape required')
        version, checksum = row['version'], row['checksum']
        if not isinstance(version, str) or version in recorded or version not in expected:
            raise ValueError('Duplicate or unknown ledger migration')
        if checksum != expected[version]:
            raise ValueError('Pinned checksum mismatch')
        recorded[version] = checksum
    if any(row['version'] not in recorded for row in baseline):
        raise ValueError('Missing installed baseline migration')
    completed = [row['version'] for row in lane if row['version'] in recorded]
    missing_prerequisites = [row['version'] for row in prerequisites if row['version'] not in recorded]
    if completed and missing_prerequisites:
        raise ValueError('Lane rows exist without compatibility predecessor')
    if completed != [row['version'] for row in lane[:len(completed)]]:
        raise ValueError('Lane is not an ordered recoverable prefix')
    return {
        'project_ref': manifest['project_ref'],
        'hosted_apply_authorized': False,
        'blockers': manifest['blockers'],
        'pending': missing_prerequisites + [row['version'] for row in lane[len(completed):]],
        'completed_lane': completed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).resolve().parents[2] / 'architecture/demo04-migration-manifest.json')
    parser.add_argument('--ledger', type=Path, required=True, help='Private JSON array of version/checksum objects; no credentials')
    parser.add_argument('--reference-root', type=Path, required=True, help='Read-only supplemental checkout containing db/identity_changes/0044-0047')
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        verify_sources(manifest, Path(__file__).resolve().parents[2], args.reference_root)
        result = plan_ledger(manifest, json.loads(args.ledger.read_text(encoding='utf-8')))
    except (ValueError, KeyError, TypeError, OSError):
        print(json.dumps({'status': 'stop', 'reason': 'invalid-or-unavailable-offline-input', 'hosted_apply_authorized': False}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
