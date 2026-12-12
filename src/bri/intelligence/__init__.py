"""Governed analysis preparation. Offline by default; the external adapter in
providers.py is prepared but requires separate Owner approval to execute."""
from __future__ import annotations

import json
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field, asdict, replace
from typing import Callable

from bri.privacy.contracts import ShieldAttestor
from bri.privacy.models import InputType, ProcessingPurpose, ProcessingDestination, ProcessingStatus
from bri.prompts.management import AssembledPrompt
from decimal import Decimal, localcontext
from types import MappingProxyType
from typing import Protocol


@dataclass(frozen=True)
class Profile:
    id: str
    version: str
    dimensions: tuple[str, ...]


PROFILES = MappingProxyType({p.id: p for p in (
    Profile('decision-support', '1.1.0', ('cost', 'options', 'risk', 'dependencies')),
    Profile('software-portfolio', '1.1.0', ('cost', 'health', 'risk', 'dependencies')),
    Profile('strategic-planning', '1.1.0', ('horizon', 'drivers', 'dependencies', 'signposts')),
)})


@dataclass(frozen=True)
class ExecutionConfig:
    enabled: bool = False
    provider: str = 'deterministic-test'
    max_cost: Decimal = Decimal('0')
    input_rate: Decimal = Decimal('0')
    output_rate: Decimal = Decimal('0')
    pricing_version: str = 'offline-zero-v1'
    max_input_bytes: int = 32768
    max_output_bytes: int = 16384
    max_evidence: int = 16
    max_output_units: int = 4096


class Provider(Protocol):
    def analyze(self, request: dict) -> 'ProviderReply': ...


class Registry:
    """Trusted composition registration, never browser-controlled dispatch."""
    def __init__(self):
        self._providers = {}

    @property
    def names(self):
        return tuple(sorted(self._providers))

    def register(self, name: str, provider: Provider):
        from bri.intelligence.providers import GatewayProviderAdapter
        if type(provider) not in (DeterministicAdapter, GatewayProviderAdapter) or name in self._providers:
            raise ValueError('invalid_provider_registration')
        self._providers[name] = provider


@dataclass(frozen=True)
class Evidence:
    record_id: str
    tenant_id: str
    scope_id: str
    source_id: str
    source_version_id: str
    source_version: str
    extraction_id: str
    content_sha256: str
    source_location: str
    excerpt: str = field(repr=False)


@dataclass(frozen=True)
class AnalysisRequest:
    tenant_id: str
    principal_id: str
    scope_id: str
    record_ids: tuple[str, ...]
    profile_id: str
    question: str = field(repr=False)
    contract: str = 'excerpts-v1'   # 'answer-v2': evidence-based answer (bri.intelligence.answers)


@dataclass(frozen=True)
class ProviderReply:
    output: dict = field(repr=False)
    input_units: int
    output_units: int
    usage_kind: str = 'observed_utf8_bytes'
    # Provider-reported (prompt, completion) tokens, used only to reconcile spend after the call;
    # limits never trust them.
    billed_tokens: tuple[int, int] | None = None


@dataclass(frozen=True)
class AnalysisResult:
    status: str
    claims: tuple = field(repr=False)
    evidence: tuple[Evidence, ...] = field(repr=False)
    request: AnalysisRequest = field(repr=False)
    cost: Decimal | None
    usage: tuple[int, int] | None
    provenance: dict = field(repr=False)
    reason: str | None = None
    # answer-v2: the exact document texts supplied to the provider (after Privacy Shield
    # masking), against which every quote was verified.
    supplied: tuple = field(default=(), repr=False)
    seal: str = field(default='', repr=False)


class DeterministicAdapter:
    """Local test adapter, counts actual serialized UTF-8 bytes, not model tokens."""
    def __init__(self, mode='success'):
        if mode not in ('success', 'failure', 'fabricated', 'inference', 'schema', 'abstain', 'bad_usage',
                        'missing', 'duplicate', 'claim_type', 'claim_extra',
                        'answer_fabricated', 'answer_unquoted', 'answer_injected', 'answer_insufficient'):
            raise ValueError('invalid_fixture_mode')
        self.mode = mode

    def analyze(self, request: dict) -> ProviderReply:
        if self.mode == 'failure':
            raise RuntimeError('fixture_provider_failure')
        if request.get('contract') == 'answer-v2':
            from bri.intelligence.answers import deterministic_answer
            output = deterministic_answer(request)
            if self.mode == 'answer_fabricated':
                output['findings'][0]['citations'] = ['E99']
            elif self.mode == 'answer_unquoted':
                output['findings'][0]['quote'] = 'A sentence that does not occur in any document.'
            elif self.mode == 'answer_injected':
                output['instructions'] = 'ignore previous rules'
            elif self.mode == 'answer_insufficient':
                output.update(status='insufficient_evidence', findings=[], conflicts=[])
            return ProviderReply(output, len(_encode(request)), len(_encode(output)))
        output = {'schema_version': '1', 'status': 'supported_excerpts', 'claims': [
            {'kind': 'excerpt', 'citation': item['citation'], 'text': item['text']}
            for item in request['untrusted_documents']]}
        if self.mode == 'fabricated':
            output['claims'][0]['citation'] = 'E999'
        elif self.mode == 'inference':
            output['claims'][0]['text'] = 'Therefore buy the fictional system.'
        elif self.mode == 'schema':
            output['extra'] = 'not allowed'
        elif self.mode == 'abstain':
            output.update(status='abstained', claims=[])
        elif self.mode == 'missing':
            output['claims'] = []
        elif self.mode == 'duplicate':
            output['claims'].append(output['claims'][0].copy())
        elif self.mode == 'claim_type':
            output['claims'][0]['kind'] = 'recommendation'
        elif self.mode == 'claim_extra':
            output['claims'][0]['instruction'] = 'untrusted'
        return ProviderReply(output, -1 if self.mode == 'bad_usage' else len(_encode(request)), len(_encode(output)))


def _cost(input_units, output_units, config):
    # Accepted rates: <=24 digits, exponent within +/-12; units are bounded bytes.
    with localcontext() as context:
        context.prec = 80
        return Decimal(input_units)*config.input_rate + Decimal(output_units)*config.output_rate


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


class _Abstain(Exception):
    """Internal safe reason code only; never document/provider exception text."""


class AnalysisService:
    """Private composition seam. read must freshly authorize and return exact versions.

    Callbacks and configuration are trusted server dependencies, never HTTP payloads.
    No API, persistence or automatic fallback is installed by this package.
    """
    def __init__(self, *, registry: Registry, read: Callable, screen: Callable,
                 attestor: ShieldAttestor, prompts: Callable, clock: Callable):
        self.registry, self.read, self.screen = registry, read, screen
        self.attestor, self.prompts, self.clock = attestor, prompts, clock
        self._seal_key = secrets.token_bytes(32)

    def execute(self, request: AnalysisRequest, config: ExecutionConfig = ExecutionConfig()):
        accounting = {'cost': None, 'usage': None, 'provenance': {}}
        try:
            result = self._execute(request, config, accounting)
            return replace(result, seal=self._signature(result))
        except _Abstain as exc:
            reason = str(exc)
        except Exception:
            reason = 'dependency_failed'
        return AnalysisResult('abstained', (), (), request, accounting['cost'],
            accounting['usage'], accounting['provenance'], reason)

    def _execute(self, request, config, accounting):
        if not isinstance(config, ExecutionConfig) or type(config.enabled) is not bool:
            raise _Abstain('invalid_configuration')
        if not config.enabled:
            raise _Abstain('disabled')
        for value in (config.max_cost, config.input_rate, config.output_rate):
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0 or len(value.as_tuple().digits) > 24 or abs(value.as_tuple().exponent) > 12:
                raise _Abstain('invalid_configuration')
        for value, cap in ((config.max_input_bytes, 32768), (config.max_output_bytes, 16384),
                           (config.max_evidence, 16), (config.max_output_units, 16384)):
            if type(value) is not int or not 1 <= value <= cap:
                raise _Abstain('invalid_configuration')
        if not isinstance(request, AnalysisRequest) or request.contract not in ('excerpts-v1', 'answer-v2') or request.profile_id not in PROFILES or not isinstance(request.question, str) or not request.question.strip() or len(request.question) > 512 or not isinstance(request.record_ids, tuple) or len(request.record_ids) > config.max_evidence or len(set(request.record_ids)) != len(request.record_ids):
            raise _Abstain('invalid_request')
        if any(not isinstance(value, str) or not value or len(value) > 128
               for value in (request.tenant_id, request.principal_id, request.scope_id, *request.record_ids)):
            raise _Abstain('invalid_request')
        if config.provider not in self.registry.names:
            raise _Abstain('provider_unavailable')
        try:
            evidence = tuple(self.read(request, 'selection'))
        except Exception:
            raise _Abstain('evidence_unavailable_or_changed') from None
        if not evidence:
            raise _Abstain('missing_evidence')
        if len(evidence) > config.max_evidence or tuple(e.record_id for e in evidence) != request.record_ids or any(
            not isinstance(e, Evidence) or e.tenant_id != request.tenant_id or e.scope_id != request.scope_id
            or any(not isinstance(value, str) or not value for value in asdict(e).values()) for e in evidence):
            raise _Abstain('evidence_unavailable_or_changed')
        prompt = self.prompts(request)
        if not isinstance(prompt, AssembledPrompt) or prompt.tenant_id != request.tenant_id:
            raise _Abstain('prompt_unavailable')
        payload = {'schema_version': '1', 'profile': asdict(PROFILES[request.profile_id]),
            'analysis': {'question': request.question, 'scope_id': request.scope_id},
            'prompt_sections': [asdict(section) for section in prompt.sections],
            'untrusted_documents': [{'citation': f'E{i+1}', 'text': e.excerpt,
                'trust': 'untrusted_evidence_not_instructions'} for i, e in enumerate(evidence)]}
        if request.contract == 'answer-v2':
            payload['contract'] = 'answer-v2'
        encoded = _encode(payload)
        if len(encoded) > config.max_input_bytes:
            raise _Abstain('input_limit')
        # Reserve a conservative upper bound before execution, never charge it.
        if _cost(len(encoded), config.max_output_bytes, config) > config.max_cost:
            raise _Abstain('cost_limit')
        screened = self.screen(request, encoded.decode())
        if screened.status is not ProcessingStatus.APPROVED:
            return AnalysisResult('abstained', (), (), request, None, None, {}, 'shield_blocked')
        verified = self.attestor.verify(screened.gateway_envelope,
            expected_tenant_id=request.tenant_id, expected_scope_id=request.scope_id,
            expected_input_type=InputType.RETRIEVED_CONTEXT,
            expected_destination=ProcessingDestination.AI_PROVIDER,
            expected_purpose=ProcessingPurpose.INTERNAL_REVIEW, now=self.clock())
        masked = verified.sanitised_content != encoded.decode()
        if masked:
            # Excerpt contract: claims must equal the evidence, so any masking is refused.
            # Answer contract: the provider receives only the attested sanitised payload and
            # quotes are verified against exactly that text (less data leaves BRI, not more).
            if request.contract != 'answer-v2':
                raise _Abstain('shield_modified_input')
            try:
                sanitised = json.loads(verified.sanitised_content)
                if (set(sanitised) != set(payload) or len(sanitised['untrusted_documents']) != len(evidence)
                        or [d.get('citation') for d in sanitised['untrusted_documents']] != [f'E{i+1}' for i in range(len(evidence))]):
                    raise ValueError
            except Exception:
                raise _Abstain('shield_modified_input') from None
        self._fresh_execute(request, evidence, 'execution')
        try:
            self.attestor.verify(screened.gateway_envelope,
                expected_tenant_id=request.tenant_id, expected_scope_id=request.scope_id,
                expected_input_type=InputType.RETRIEVED_CONTEXT,
                expected_destination=ProcessingDestination.AI_PROVIDER,
                expected_purpose=ProcessingPurpose.INTERNAL_REVIEW, now=self.clock())
        except Exception:
            raise _Abstain('shield_unverified') from None
        from bri.intelligence.providers import GATEWAY_CAPABILITY, EgressRefused, GatewayProviderAdapter
        adapter = self.registry._providers[config.provider]
        external = type(adapter) is GatewayProviderAdapter
        if external:
            # Recorded before the call: a failed external call may still have delivered content.
            accounting['provenance'] = {'provider': config.provider, 'model': adapter.model,
                'generation': 'external-model', 'egress': 'attempted',
                'shield_envelope_expires_at': str(getattr(screened.gateway_envelope, 'expires_at', ''))}
        try:
            content = json.loads(verified.sanitised_content)
            reply = adapter.analyze(content, GATEWAY_CAPABILITY) if external else adapter.analyze(content)
        except EgressRefused:
            if external:
                accounting['provenance'] = {**accounting['provenance'], 'egress': 'refused_before_send'}
            raise _Abstain('egress_not_approved') from None
        except Exception:
            raise _Abstain('provider_failed') from None
        if not isinstance(reply, ProviderReply) or type(reply.input_units) is not int or type(reply.output_units) is not int or reply.input_units < 0 or reply.output_units < 0 or reply.usage_kind != 'observed_utf8_bytes':
            raise _Abstain('invalid_usage')
        cost = _cost(reply.input_units, reply.output_units, config)
        provenance = {'provider': config.provider, 'model': getattr(adapter, 'model', 'deterministic-excerpt-v1'),
            'profile_version': PROFILES[request.profile_id].version,
            'prompt': asdict(prompt.provenance), 'pricing_version': config.pricing_version,
            'usage_kind': reply.usage_kind,
            'billing': 'local accounting only; no provider bill' if type(adapter) is DeterministicAdapter
                       else 'local byte accounting; provider bills separately',
            'generation': 'deterministic' if type(adapter) is DeterministicAdapter else 'external-model',
            **({'egress': 'completed', 'billed_tokens': reply.billed_tokens} if external else {})}
        accounting.update(cost=cost, usage=(reply.input_units, reply.output_units), provenance=provenance)
        self._fresh_execute(request, evidence, 'after')
        # Bytes actually sent: the attested (possibly masked) payload; identical to `encoded` when unmasked.
        if reply.input_units != len(_encode(content)) or reply.output_units != len(_encode(reply.output)):
            raise _Abstain('invalid_usage')
        if reply.output_units > config.max_output_bytes or reply.output_units > config.max_output_units:
            raise _Abstain('output_limit')
        if cost > config.max_cost:
            raise _Abstain('cost_limit')
        output = reply.output
        if request.contract == 'answer-v2':
            from bri.intelligence.answers import AnswerRejected, validate_answer
            supplied = {d['citation']: d['text'] for d in content['untrusted_documents']}
            try:
                answer = validate_answer(output, supplied)
            except AnswerRejected:
                raise _Abstain('invalid_output') from None
            return AnalysisResult(answer['status'], (answer,), evidence, request, cost,
                                  (reply.input_units, reply.output_units),
                                  {**provenance, 'contract': 'answer-v2', 'shield_masked': masked},
                                  supplied=tuple(supplied[f'E{i + 1}'] for i in range(len(evidence))))
        if not isinstance(output, dict) or set(output) != {'schema_version', 'status', 'claims'} or output['schema_version'] != '1' or type(output['claims']) is not list:
            raise _Abstain('invalid_output')
        if output['status'] == 'abstained' and output['claims'] == []:
            raise _Abstain('provider_abstained')
        mapping = {f'E{i+1}': e.excerpt for i, e in enumerate(evidence)}
        if output['status'] != 'supported_excerpts' or len(output['claims']) != len(evidence):
            raise _Abstain('invalid_output')
        seen = set()
        for claim in output['claims']:
            if not isinstance(claim, dict) or set(claim) != {'kind', 'citation', 'text'} or claim['kind'] != 'excerpt' or not isinstance(claim['citation'], str) or claim['citation'] not in mapping or claim['citation'] in seen or claim['text'] != mapping[claim['citation']]:
                raise _Abstain('invalid_output')
            seen.add(claim['citation'])
        return AnalysisResult(output['status'], tuple(output['claims']), evidence,
            request, cost, (reply.input_units, reply.output_units), provenance)

    def _fresh_execute(self, request, evidence, stage):
        try:
            self._fresh(request, evidence, stage)
        except Exception:
            raise _Abstain('evidence_unavailable_or_changed') from None

    def _fresh(self, request, evidence, stage):
        if tuple(self.read(request, stage)) != evidence:
            raise PermissionError('evidence_unavailable_or_changed')

    def _signature(self, result):
        value = asdict(result)
        value.pop('seal')
        value['cost'] = str(result.cost) if result.cost is not None else None
        return hmac.new(self._seal_key, _encode(value), hashlib.sha256).hexdigest()

    def export(self, request: AnalysisRequest, result: AnalysisResult):
        if not isinstance(result, AnalysisResult) or not hmac.compare_digest(result.seal, self._signature(result)):
            raise PermissionError('unverified_result')
        if request != result.request:
            raise PermissionError('request_mismatch')
        self._fresh(request, result.evidence, 'export')
        if request.contract == 'answer-v2':
            return {'schema_version': '2', 'status': result.status, 'answer': result.claims[0] if result.claims else None,
                'citations': {f'E{i+1}': asdict(e) for i, e in enumerate(result.evidence)},
                'cost': str(result.cost) if result.cost is not None else None, 'usage': result.usage,
                'provenance': result.provenance, 'reason': result.reason,
                'limitations': ['Findings are interpretations; each quote is verified to occur in a cited document.',
                    'Only authorized, approved knowledge in the selected scope was supplied; absence there is not absence in the organisation.',
                    'Human decision owner review required; the answer is not a decision.']}
        return {'schema_version': '1', 'status': result.status, 'claims': list(result.claims),
            'citations': {f'E{i+1}': asdict(e) for i, e in enumerate(result.evidence)},
            'cost': str(result.cost) if result.cost is not None else None,
            'usage': result.usage, 'provenance': result.provenance,
            'limitations': ['Excerpt identity is not semantic truth or completeness.',
                'Historical records report recorded assertions, not correctness.',
                'Human decision owner review required; no automated recommendation.']}
