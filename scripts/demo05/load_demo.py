#!/usr/bin/env python3
"""Explicitly approved, resumable submission of the original fictional Noordlicht pack."""
from pathlib import Path
import hashlib
import json
import os
import re
import stat
import fcntl
import tempfile
from contextlib import contextmanager
from uuid import UUID, uuid5, NAMESPACE_URL
import base64
import httpx
from bri.api.authentication import SupabaseTokenVerifier
from bri.knowledge.metadata import parse_proposed_metadata

PROJECT = 'bwqdyibvuecgthtatrtv'
TENANT = 'tenant-synth-noordlicht'
MANIFEST_HASH = 'f38a68dcb31a354b210fb7f8a656985abc135a85354d59f2914143f64b48895a'
ROOT = Path(__file__).resolve().parents[2]

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def approval_phrase(target):
    return 'SUBMIT-NOORDLICHT-16:' + digest(canonical(target))


def validate_target(target, approval, *, isolated_test=False):
    from urllib.parse import urlsplit
    from uuid import UUID
    try:
        if set(target) != {'project', 'environment', 'tenant', 'origin', 'actor', 'nodes', 'classifications'}:
            raise ValueError
        parsed = urlsplit(target['origin'])
        loopback = isolated_test and parsed.scheme == 'http' and parsed.hostname == '127.0.0.1'
        if (target['project'] != PROJECT or target['tenant'] != TENANT
                or target['environment'] != ('isolated-fixture' if isolated_test else 'hosted-development')
                or (isolated_test and not loopback)
                or (parsed.scheme != 'https' and not loopback) or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.path
                or (parsed.port not in (None, 443) and not loopback)
                or (parsed.hostname in ('localhost', '127.0.0.1', '::1') and not loopback)
                or str(UUID(target['actor'])) != target['actor'] or not UUID(target['actor']).int
                or not isinstance(target['nodes'], dict) or not isinstance(target['classifications'], dict)
                or approval != approval_phrase(target)):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused('exact trusted target and explicit execution approval required') from None


class Refused(Exception):
    """Safe operator-facing refusal; never include credential or upstream content."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_pack(root):
    root = Path(root).resolve()
    raw = (root / 'manifest.json').read_bytes()
    if digest(raw) != MANIFEST_HASH:
        raise Refused('original manifest changed')
    manifest = json.loads(raw)
    documents = manifest['documents']
    if len(documents) != 16 or [d['document_id'] for d in documents] != manifest['ingestion_order']:
        raise Refused('original ingestion order changed')
    pack = []
    for document in documents:
        path = (root / document['path']).resolve()
        if not path.is_relative_to(root):
            raise Refused('original path changed')
        body = path.read_bytes()
        if len(body) != document['bytes'] or digest(body) != document['sha256']:
            raise Refused('original document changed')
        pack.append((document, body))
    return pack


UPLOAD = '/v1/knowledge-metadata/{format}/uploads'
STATUS = {'csv': '/v1/sources/csv/', 'xlsx': '/v1/intake/xlsx/'}
MEDIA = {'csv': 'text/csv', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
STATES = {'csv': {'creating', 'ready', 'processing', 'proposed', 'failed', 'approved', 'rejected'},
          'xlsx': {'creating', 'ready', 'processing', 'proposed', 'failed'}}


def require_uuid(value):
    try:
        parsed = UUID(value)
        if not parsed.int or str(parsed) != value:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise Refused('invalid native identifier') from None
    return value


def commands(pack, target):
    result = []
    units = {d['responsible_unit'] for d, _ in pack}
    labels = {d['classification_label'] for d, _ in pack}
    if set(target['nodes']) != units or set(target['classifications']) != labels:
        raise Refused('exact operator-supplied node and classification mappings required')
    for document, body in pack:
        node = target['nodes'][document['responsible_unit']]
        if not isinstance(node, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', node):
            raise Refused('invalid mapped node')
        metadata = {**document['proposed_metadata_template'],
                    'primary_classification_id': target['classifications'][document['classification_label']]}
        try:
            parse_proposed_metadata(metadata)
        except (ValueError, TypeError):
            raise Refused('invalid proposed metadata') from None
        encoded = base64.urlsafe_b64encode(canonical(metadata)).rstrip(b'=').decode('ascii')
        result.append({'document_id': document['document_id'], 'format': document['format'],
                       'sha256': document['sha256'], 'bytes': len(body), 'node': node,
                       'metadata': metadata, 'metadata_header': encoded})
    return result


def private_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise Refused('checkpoint files must be private owner-only regular files')


@contextmanager
def checkpoint_lock(path):
    path = Path(path).absolute()
    parent = path.parent
    info = parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or parent.resolve() != parent or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise Refused('checkpoint directory must already be private owner-only (0700), without symlinks')
    fd = os.open(str(path) + '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        private_file(Path(str(path) + '.lock'))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused('another loader holds this checkpoint') from None
        if path.exists() or path.is_symlink():
            private_file(path)
        yield
    finally:
        os.close(fd)


def save_checkpoint(path, value):
    fd, temporary = tempfile.mkstemp(prefix='.demo05-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(canonical(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def receipt(response, fmt, *, expected=None, status=200):
    if response.status_code != status:
        raise Refused('native request unavailable or denied; retain original checkpoint and keys')
    try:
        data = response.json()
        if type(data) is not dict or set(data) != {'id', 'state'} or data['state'] not in STATES[fmt]:
            raise ValueError
        require_uuid(data['id'])
        if expected is not None and data['id'] != expected:
            raise ValueError
        return data
    except (ValueError, TypeError, Refused):
        raise Refused('ambiguous native receipt; retain original checkpoint and keys') from None


async def authoritative_mapping(client, target, command_list, *, operation='submit'):
    async def get(path):
        response = await client.get(path)
        if response.status_code != 200:
            raise Refused('authoritative target or mapping preflight denied')
        try:
            return response.json()
        except ValueError:
            raise Refused('invalid authoritative preflight response') from None
    if await get('/v1/me/tenants') != {'tenant_ids': [TENANT]}:
        raise Refused('exact Noordlicht tenant context required')
    if await get('/v1/me/workspace') != {'workspace': 'customer'}:
        raise Refused('ordinary customer workspace required; no platform/admin loading')
    structure = await get('/v1/organizations/structure')
    if type(structure) is not dict or type(structure.get('nodes')) is not list:
        raise Refused('invalid authoritative node response')
    visible = {node['node_id'] for node in structure['nodes']}
    seen = set()
    for command in command_list:
        if command['node'] not in visible:
            raise Refused('mapped node absent from authorized organization response')
        selection = (command['format'], command['node'])
        if selection in seen:
            continue
        seen.add(selection)
        entries = await get('/v1/knowledge-metadata/catalogue/selection/' + selection[0] + '_' + operation + '/' + selection[1])
        expected_keys = {'category_id', 'category_label', 'classification_id', 'label', 'description', 'retired'}
        if (type(entries) is not list or any(type(e) is not dict or set(e) != expected_keys
                or e['retired'] is not False for e in entries)):
            raise Refused('invalid authoritative classification response')
        allowed = {e['classification_id'] for e in entries}
        if len(allowed) != len(entries):
            raise Refused('duplicate authoritative classifications')
        for item in command_list:
            if (item['format'], item['node']) == selection and item['metadata']['primary_classification_id'] not in allowed:
                raise Refused('mapped classification absent from exact authorized selection')


def operation_key(binding, command):
    return str(uuid5(NAMESPACE_URL, 'bri-demo05:' + digest(canonical(binding)) + ':' + command['document_id']))


def validate_checkpoint(state, binding):
    if (type(state) is not dict or set(state) != {'version', 'binding', 'items'} or state['version'] != 1
            or state['binding'] != binding or type(state['items']) is not list or len(state['items']) != 16):
        raise Refused('checkpoint original files, target, scope, actor or metadata changed')
    ids = set()
    for item, command in zip(state['items'], binding['commands']):
        if (type(item) is not dict or set(item) != {'key', 'status', 'receipt'}
                or item['status'] not in {'pending', 'ambiguous', 'confirmed'}):
            raise Refused('invalid checkpoint state')
        if item['key'] != operation_key(binding, command):
            raise Refused('original deterministic checkpoint key changed; automatic rekey forbidden')
        known = item['receipt']
        if known is None:
            if item['status'] == 'confirmed':
                raise Refused('confirmed checkpoint has no native receipt')
        else:
            if (type(known) is not dict or set(known) != {'id', 'state'}
                    or known['state'] not in STATES[command['format']] or item['status'] == 'pending'):
                raise Refused('invalid checkpoint receipt')
            require_uuid(known['id'])
            if known['id'] in ids:
                raise Refused('duplicate native job receipt in checkpoint')
            ids.add(known['id'])


async def load(target, checkpoint, approval, token, publishable_key, *, pack_root=None,
               isolated_test=False, provider_client=None, reconcile=False):
    validate_target(target, approval, isolated_test=isolated_test)
    if provider_client is not None and not isolated_test:
        raise Refused('provider transport injection is isolated-test-only')
    if os.environ.get('SSLKEYLOGFILE'):
        raise Refused('TLS key logging is forbidden')
    pack = read_pack(pack_root or ROOT / 'demo/noordlicht')
    command_list = commands(pack, target)
    checkpoint = Path(checkpoint).absolute()
    binding = {'target': target, 'manifest_sha256': MANIFEST_HASH, 'commands': command_list}
    with checkpoint_lock(checkpoint):
        state = None
        if checkpoint.exists():
            state = json.loads(checkpoint.read_bytes())
            validate_checkpoint(state, binding)
        # Reuse the accepted provider verifier: /user accepts this exact token before any claims are trusted.
        async with httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as provider:
            identity = await SupabaseTokenVerifier('https://' + PROJECT + '.supabase.co', publishable_key,
                                                   client=provider_client or provider).verify(token)
        if identity.auth_user_id != target['actor']:
            raise Refused('provider-verified actor differs from approved actor')
        async with httpx.AsyncClient(base_url=target['origin'], timeout=30, trust_env=False, follow_redirects=False,
                                     headers={'Authorization': 'Bearer ' + token}) as client:
            await authoritative_mapping(client, target, command_list)
            if state is None:
                state = {'version': 1, 'binding': binding,
                         'items': [{'key': operation_key(binding, command),
                                    'status': 'pending', 'receipt': None} for command in command_list]}
                save_checkpoint(checkpoint, state)
            for command, (_, body), item in zip(command_list, pack, state['items']):
                fmt = command['format']
                if item['status'] == 'confirmed':
                    known = item['receipt']
                    response = await client.get(STATUS[fmt] + require_uuid(known['id']))
                    receipt(response, fmt, expected=known['id'])
                    continue
                if item['status'] == 'ambiguous' and not reconcile:
                    raise Refused('ambiguous previous attempt: explicit same-key reconciliation required')
                # Persist intent BEFORE dispatch. Even process death keeps the original key.
                item['status'] = 'ambiguous'
                save_checkpoint(checkpoint, state)
                try:
                    accepted = item['receipt']
                    if accepted is None:
                        response = await client.post(UPLOAD.format(format=fmt), content=body, headers={
                            'Content-Type': MEDIA[fmt], 'X-Node-ID': command['node'],
                            'Idempotency-Key': item['key'], 'X-BRI-Metadata': command['metadata_header']})
                        accepted = receipt(response, fmt, status=202)
                        if any(other is not item and other['receipt'] is not None
                               and other['receipt']['id'] == accepted['id'] for other in state['items']):
                            raise Refused('duplicate native job receipt for distinct original documents')
                        item['receipt'] = accepted
                        save_checkpoint(checkpoint, state)
                    # A receipt is not enough: read back this exact native target before confirming.
                    response = await client.get(STATUS[fmt] + accepted['id'])
                    receipt(response, fmt, expected=accepted['id'])
                except httpx.HTTPError:
                    raise Refused('ambiguous transport outcome; retain checkpoint and reconcile the same key') from None
                item['receipt'] = accepted
                item['status'] = 'confirmed'
                save_checkpoint(checkpoint, state)
    queue = submission_queue(state)
    return {'counts': {'total': len(pack), 'csv': sum(c['format'] == 'csv' for c in command_list),
                       'xlsx': sum(c['format'] == 'xlsx' for c in command_list),
                       'confirmed': sum(i['status'] == 'confirmed' for i in state['items'])},
            'submitter': identity.auth_user_id, 'review_queue': queue,
            'review_instructions': 'No review executed. Wait for native processing to reach proposed. '
                'Use a distinct authorized reviewer account with native AAL2, inspect each exact detail and '
                'metadata, then use the existing review workflow. Approval does not publish or grant reads.'}


def submission_queue(state):
    return [{'document_id': command['document_id'], 'format': command['format'],
             'id': item['receipt']['id'],
             'detail': '/v1/knowledge-metadata/' + command['format'] + '/review/' + item['receipt']['id'],
             'native_queue': '/v1/knowledge/proposals/' + command['format'],
             'native_detail': '/v1/knowledge/proposals/' + command['format'] + '/' + command['format'] + ':' + item['receipt']['id']}
            for command, item in zip(state['binding']['commands'], state['items'])
            if item['status'] == 'confirmed']


def reviewer_queue(state, verified_actor):
    require_uuid(verified_actor)
    if verified_actor == state['binding']['target']['actor']:
        raise Refused('self-review is forbidden; use a distinct provider-verified authorized account')
    return submission_queue(state)


async def authenticated_review_queue(target, checkpoint, token, publishable_key, *,
                                     isolated_test=False, provider_client=None):
    """GET-only reviewer handoff; no decision or approval command exists here."""
    validate_target(target, approval_phrase(target), isolated_test=isolated_test)
    if provider_client is not None and not isolated_test:
        raise Refused('provider transport injection is isolated-test-only')
    checkpoint = Path(checkpoint).absolute()
    if os.environ.get('SSLKEYLOGFILE'):
        raise Refused('TLS key logging is forbidden')
    command_list = commands(read_pack(ROOT / 'demo/noordlicht'), target)
    binding = {'target': target, 'manifest_sha256': MANIFEST_HASH, 'commands': command_list}
    with checkpoint_lock(checkpoint):
        state = json.loads(checkpoint.read_bytes())
        validate_checkpoint(state, binding)
        async with httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as provider:
            identity = await SupabaseTokenVerifier('https://' + PROJECT + '.supabase.co', publishable_key,
                                                   client=provider_client or provider).verify(token)
        queue = reviewer_queue(state, identity.auth_user_id)
        async with httpx.AsyncClient(base_url=target['origin'], timeout=30, trust_env=False, follow_redirects=False,
                                     headers={'Authorization': 'Bearer ' + token}) as client:
            await authoritative_mapping(client, target, command_list, operation='review')
    return {'reviewer': identity.auth_user_id, 'review_queue': queue,
            'instructions': 'GET the exact native proposal and metadata detail under your reviewer account. '
                'Wait for proposed; inspect the original and proposed metadata. Use the existing native review '
                'workflow for each decision. No decisions, publication, activation or grants executed by this helper.'}


def main(argv=None):
    import argparse
    import asyncio
    import getpass
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mapping', type=Path, required=True, help='Private operator-trusted deployment/mapping JSON (0600)')
    parser.add_argument('--checkpoint', type=Path, help='Private checkpoint in an existing 0700 directory')
    parser.add_argument('--print-approval', action='store_true', help='Offline only: show target/mapping-bound execution phrase')
    parser.add_argument('--approve', help='Exact explicit execution approval phrase; never a credential')
    parser.add_argument('--reconcile', action='store_true', help='Explicitly reconcile ambiguous attempts with original key/payload only')
    parser.add_argument('--review-queue', action='store_true', help='GET-only handoff for a different provider-verified reviewer account')
    args = parser.parse_args(argv)
    try:
        private_file(args.mapping)
        target = json.loads(args.mapping.read_bytes())
        if args.print_approval:
            validate_target(target, approval_phrase(target))
            if args.approve or args.reconcile or args.review_queue:
                raise Refused('offline approval output cannot be combined with execution modes')
            print(approval_phrase(target))
            return 0
        if args.checkpoint is None:
            raise Refused('private checkpoint path required')
        if args.review_queue:
            if args.approve or args.reconcile:
                raise Refused('review handoff cannot execute submission or reconciliation')
            validate_target(target, approval_phrase(target))
        else:
            validate_target(target, args.approve)
        def credential(name, prompt):
            value = os.environ.get(name)
            if value:
                return value
            if not sys.stdin.isatty():
                raise Refused('native user credentials required through private environment or masked terminal prompt')
            return getpass.getpass(prompt)
        token = credential('BRI_DEMO05_ACCESS_TOKEN', 'Native AAL2 user access token (masked): ')
        key = credential('BRI_DEMO05_PUBLISHABLE_KEY', 'Project publishable key (masked): ')
        if args.review_queue:
            result = asyncio.run(authenticated_review_queue(target, args.checkpoint, token, key))
        else:
            result = asyncio.run(load(target, args.checkpoint, args.approve, token, key, reconcile=args.reconcile))
        print(json.dumps(result, indent=2))
        return 0
    except Refused as exc:
        print('DEMO05 refused: ' + str(exc), file=sys.stderr)
        return 2
    except Exception:
        print('DEMO05 unavailable; details suppressed. Preserve checkpoint and original keys; no success assumed.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
