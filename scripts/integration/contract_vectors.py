"""Generate the shared request-signing test vectors for the BRI integration contract v1.

Deterministic: fixed test keys (derived from public seeds), fixed timestamps, nonces and bodies. Run:
    python scripts/integration/contract_vectors.py > docs/integration/bri-integration-v1-test-vectors.json
The test keys are for tests only and must never be registered in any environment.
"""
import base64
import hashlib
import json
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PREFIX = '/integration/v1'


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def key(label: str) -> tuple[Ed25519PrivateKey, bytes, bytes]:
    seed = hashlib.sha256(f'bri-integration-contract-v1 test key {label}'.encode()).digest()
    private = Ed25519PrivateKey.from_private_bytes(seed)
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private, seed, public


def canonical_query(pairs: list[tuple[str, str]]) -> str:
    from urllib.parse import quote
    enc = [(quote(k, safe='-._~'), quote(v, safe='-._~')) for k, v in pairs]
    return '&'.join(f'{k}={v}' for k, v in sorted(enc))


def operator_header(operator: dict) -> str:
    return b64url(json.dumps(operator, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))


def canonical(method, path, query, timestamp, nonce, idempotency, key_id, operator_b64, body: bytes) -> str:
    return '\n'.join(['BRI-INTEGRATION-V1', method.upper(), path, query, timestamp, nonce, idempotency, key_id,
                      hashlib.sha256(operator_b64.encode('ascii')).hexdigest(), hashlib.sha256(body).hexdigest()])


def request_digest(method, path, query, body: bytes) -> str:
    return hashlib.sha256('\n'.join([method.upper(), path, query, hashlib.sha256(body).hexdigest()]).encode()).hexdigest()


def main() -> None:
    private, seed, public = key('A')
    _, _, other_public = key('B')
    operator = {'sub': '6f1d2c3b-4a59-4e8f-9b0a-1c2d3e4f5a6b', 'name': 'Test Operator',
                'permissions': ['bri.customers.read', 'bri.customers.provision', 'bri.entitlements.manage',
                                'bri.lifecycle.manage', 'bri.onboarding.manage', 'bri.setup_mode.manage'],
                'aal': 'aal2', 'mfa_at': '2026-12-18T11:55:00Z'}
    op = operator_header(operator)
    cases = [
        ('capabilities', 'GET', f'{PREFIX}/capabilities', [], '', b''),
        ('lookup by reference', 'GET', f'{PREFIX}/environments', [('brs_environment_ref', 'BRS-ENV-00042')], '', b''),
        ('provision', 'POST', f'{PREFIX}/environments', [], '0b6e1f52-2f0a-4d43-9a57-6f1e0d6c2a10',
         json.dumps({'brs_environment_ref': 'BRS-ENV-00042', 'brs_customer_id': '9a3c1e7d-0b5f-4c2e-8d61-2f4a6b8c0d12',
                     'name': 'Noorderzon Zorg', 'organisation_type': 'Healthcare'}, separators=(',', ':')).encode()),
        ('entitlements with suspension', 'PUT', f'{PREFIX}/environments/tenant-brs-env-00042/entitlements', [],
         '5d0c8a3e-7b21-4f9e-a6d4-3c2b1a0f9e88',
         json.dumps({'revision': 3, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'suspended',
                     'reason': 'Contract ended pending renewal'}, separators=(',', ':')).encode()),
        ('prepare administrators (unicode, pretty-printed body)', 'POST',
         f'{PREFIX}/environments/tenant-brs-env-00042/administrators', [], 'c47e2b19-1d8a-4a0b-b5f3-90e7d6c5b4a3',
         json.dumps({'administrators': [
             {'first_name': 'Zoë', 'last_name': 'de Vries', 'email': 'zoe@noorderzon.example', 'setup': 'email'},
             {'first_name': 'Ruben', 'last_name': 'Bakker', 'email': 'ruben@noorderzon.example', 'setup': 'temporary_password'}]},
             indent=2, ensure_ascii=False).encode('utf-8')),
    ]
    vectors = []
    for i, (name, method, path, query_pairs, idem, body) in enumerate(cases):
        ts = f'2026-12-18T12:{i:02d}:00Z'
        nonce = b64url(hashlib.sha256(f'nonce {i}'.encode()).digest()[:16])
        q = canonical_query(query_pairs)
        c = canonical(method, path, q, ts, nonce, idem, 'brs-test-1', op, body)
        sig = private.sign(c.encode('utf-8'))
        vectors.append({'name': name, 'method': method, 'path': path, 'query': query_pairs, 'canonical_query': q,
                        'headers': {'BRI-Integration-Key': 'brs-test-1', 'BRI-Integration-Timestamp': ts,
                                    'BRI-Integration-Nonce': nonce, 'Idempotency-Key': idem or None,
                                    'BRI-Integration-Operator': op, 'BRI-Integration-Signature': b64url(sig)},
                        'body_utf8': body.decode('utf-8'), 'body_sha256': hashlib.sha256(body).hexdigest(),
                        'operator_sha256': hashlib.sha256(op.encode()).hexdigest(),
                        'canonical_string': c, 'signature_hex': sig.hex(), 'valid': True,
                        'request_digest': request_digest(method, path, q, body)})
    base = vectors[3]
    tampered_body = base['body_utf8'].replace('"suspended"', '"active"')
    negatives = [
        {'name': 'body changed after signing', 'of': base['name'], 'body_utf8': tampered_body,
         'expect': 'invalid_signature'},
        {'name': 'signed by another key (key B) under key id brs-test-1', 'of': base['name'],
         'signature': b64url(key('B')[0].sign(base['canonical_string'].encode())), 'expect': 'invalid_signature'},
        {'name': 'operator header changed (permission removed)', 'of': base['name'],
         'operator': operator_header({**operator, 'permissions': ['bri.customers.read']}), 'expect': 'invalid_signature'},
        {'name': 'path changed', 'of': base['name'], 'path': f'{PREFIX}/environments/tenant-other/entitlements',
         'expect': 'invalid_signature'},
        {'name': 'malleable signature (S + L)', 'of': base['name'],
         'signature': b64url(bytes.fromhex(base['signature_hex'])[:32] + (int.from_bytes(bytes.fromhex(base['signature_hex'])[32:], 'little')
                              + 2**252 + 27742317777372353535851937790883648493).to_bytes(32, 'little')), 'expect': 'invalid_signature'},
    ]
    json.dump({'contract': 'bri-integration-v1', 'warning': 'TEST KEYS ONLY. Never register these keys in any environment.',
               'keys': {'brs-test-1': {'seed_hex': seed.hex(), 'public_key_b64url': b64url(public), 'public_key_hex': public.hex()},
                        'brs-test-2 (key B)': {'public_key_b64url': b64url(other_public)}},
               'operator': operator, 'vectors': vectors, 'negative': negatives}, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write('\n')


if __name__ == '__main__':
    main()
