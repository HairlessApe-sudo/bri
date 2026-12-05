"""Explicit pinned rollout; no glob discovery and no authority inferred from plans."""
from hashlib import sha256
import json
from pathlib import Path
import re
from scripts.demo04.migration_plan import plan_ledger, verify_sources

PROJECT = 'bwqdyibvuecgthtatrtv'
MANIFEST_SHA256 = '7dcd1ca3e9681ce31a9b52e36c31a3f1952b9f14b09f3a0163c873ac1028f393'
ROOT = Path(__file__).resolve().parents[3]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def build_plan(manifest, ledger, extension=None):
    # Pin semantics, not JSON whitespace: compare against the original byte-pinned manifest.
    raw = (ROOT/'architecture/demo04-migration-manifest.json').read_bytes()
    if sha256(raw).hexdigest() != MANIFEST_SHA256 or manifest != json.loads(raw):
        raise ValueError('Original manifest drift')
    result = plan_ledger(manifest, [r for r in ledger if extension is None or r['version'] not in {e['version'] for e in extension.get('append', [])}])
    rows = manifest.get('prerequisites', []) + manifest['lane']
    appended = []
    if extension is not None:
        if set(extension) != {'base_manifest_sha256','append'} or extension['base_manifest_sha256'] != MANIFEST_SHA256:
            raise ValueError('Extension must bind original pins')
        for row in extension['append']:
            if (set(row) != {'version','path','sha256','source'} or row['source'] != 'repository'
                    or not re.fullmatch(r'\d{4}_[a-z0-9_]+', row['version'])
                    or row['version'] <= '0048_zzzz' or not re.fullmatch(r'[0-9a-f]{64}', row['sha256'])
                    or row['version'] in {r['version'] for r in rows+appended+manifest['baseline']}):
                raise ValueError('Invalid explicit extension')
            if appended and row['version'] <= appended[-1]['version']:
                raise ValueError('Extension order')
            appended.append(row)
    expected = manifest['baseline'] + rows + appended
    known = {r['version']:r['sha256'] for r in expected}
    installed = {}
    for r in ledger:
        if set(r) != {'version','checksum'} or r['version'] in installed or known.get(r['version']) != r['checksum']:
            raise ValueError('Unknown, duplicate or changed ledger row')
        installed[r['version']] = r['checksum']
    order = rows + appended
    complete = [r for r in order if r['version'] in installed]
    if complete != order[:len(complete)]:
        raise ValueError('Not an exact recoverable prefix')
    result.update(pending=[r['version'] for r in order[len(complete):]],
                  before=sorted(ledger,key=lambda r:r['version']),
                  after=sorted([{'version':r['version'],'checksum':r['sha256']} for r in expected],key=lambda r:r['version']),
                  files=order[len(complete):], base_manifest_sha256=MANIFEST_SHA256,
                  extension=extension, initial_appointment_before_rollout=True)
    result['plan_sha256'] = digest(result)
    return result


def verify_plan_sources(manifest, reference, extension=None):
    verify_sources(manifest, ROOT, reference)
    for row in (extension or {}).get('append', []):
        path = (ROOT/row['path']).resolve()
        if not path.is_relative_to(ROOT) or sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Extension source checksum/path')


def ledger_digest(rows):
    return sha256('\n'.join(r['version']+':'+r['checksum'] for r in sorted(rows,key=lambda r:r['version'])).encode()).hexdigest()
