# DEMO05 WP9 — governed AI preparation (offline only)

## Shipped boundary

`src/bri/intelligence` is an opt-in **private Python composition seam**, not an HTTP API or a generative product release. Existing three deterministic web profiles are not replaced, and there is no automatic AI fallback. The Python profile IDs, versions (`1.1.0`) and dimension ordering match that legacy profile family; they do not claim new semantic assessments.

Only the built-in deterministic excerpt test adapter can be registered. No HTTP client, external SDK, API key setting, environment-provider discovery, model download, paid invocation, arbitrary tools or remote fallback exists. Registering any other implementation is rejected before dispatch. Aliases and deterministic failure adapters demonstrate registry selection without editing service dispatch. `Provider` is the future implementation protocol, **not permission to enable a network implementation**. Python trusted dependencies are not an OS sandbox; replacing the program or trusted callbacks is outside this guarantee.

The local fixture composes the existing `is_authorized` exact-scope primitives, `PromptManager` create/approve/activate/assemble lifecycle, `PrivacyShieldService`, versioned regional signature configuration, `TenantContextAuthority`, and `ShieldAttestor`. This repository had no existing executable provider gateway to reuse. The new service's gate verifies the existing attestation and exact payload binding; no alternate live Gateway is claimed.

## Runnable fictional exercise

From the repository root, using an interpreter with the repository's existing dependencies (`psycopg` is imported by the prompt package):

```sh
PYTHONPATH=src python -m bri.intelligence --fixture
PYTHONPATH=src python -m unittest discover -s tests -p 'test_demo05_intelligence*.py' -v
```

The fixture reads no credentials or protected/live data, opens no database, starts no listener, and writes nothing. It emits JSON with one fictional Orion excerpt, citation `E1`, actual serialized-byte usage, zero local accounting cost, profile/prompt provenance and human-review limitations. Its synthetic signing keys are fixture-only, not production credentials. The fixture explicitly enables only its local adapter; the service default remains off.

## Bounded parent integration contract

Imports are from `bri.intelligence`:

```python
service = AnalysisService(
    registry=trusted_registry,
    read=current_authorized_evidence_reader,
    screen=privacy_shield_processor,
    attestor=server_attestor,
    prompts=authorized_prompt_assembler,
    clock=aware_server_clock,
)
result = service.execute(server_request, trusted_execution_config)
if result.status == 'supported_excerpts':
    report = service.export(server_request, result)  # performs another protected read
```

No endpoint, browser integration, database adapter or new grants are installed here. Parent approval is required before exposing an integration. Never deserialize `ExecutionConfig`, registry, callbacks, principal identity or tenant authority from browser input. Resolve them at a trusted server boundary. The request dataclass is not proof of authorization.

### Server-resolved request and evidence

`AnalysisRequest(tenant_id, principal_id, scope_id, record_ids, profile_id, question)` holds one exact scope, an ordered tuple of exact requested record IDs, a known profile ID and a nonempty question of at most 512 characters. Identifiers are preserved without normalization. Membership, purpose/action grants, source grants and source lifecycle are **not decided by the adapter**.

`read(request, stage) -> tuple[Evidence, ...]` is a mandatory trusted protected-reader dependency. It must freshly resolve the current principal/session, active tenant membership, exact action and exact node, record visibility, approved lifecycle, source-version/extraction visibility and current grants **on every invocation**. It must validate captured excerpts against the authorized actual source and return only the exact ordered requested records, without broadening to descendants or returning inaccessible titles/counts. It must bound its own underlying scan/allocation; this package bounds retained selected evidence, not an arbitrary upstream database query. Missing, denied or changed evidence must fail closed, not silently select fewer records.

Stages: `selection`, `execution` (immediately before adapter dispatch), `after` (before publishing output), and `export`. Every subsequent tuple must equal the captured immutable tuple including provenance and excerpt bytes. A provider output cannot choose another scope, record or citation target. Fresh reads are not a transactional snapshot or a guarantee against revocation immediately after the final check. Hosted identity/database authorization integration remains the parent's responsibility; the fixture is not hosted qualification.

`Evidence` fields are `record_id`, `tenant_id`, `scope_id`, `source_id`, `source_version_id`, `source_version`, `extraction_id`, `content_sha256`, `source_location`, `excerpt`. `content_sha256` denotes the actual captured source/extraction digest supplied by the protected reader, **not a digest manufactured from an arbitrary model quote**. Do not treat the nonempty-field check as independent cryptographic source verification. No storage keys/paths are needed or returned.

### Prompt and Shield dependencies

`prompts(request) -> AssembledPrompt` should call the existing authorized `PromptManager.assemble` with the freshly server-resolved principal. It must preserve platform/client version IDs and content hashes from the manager's consistent active pair. A request/tenant mismatch abstains. User questions and documents are structured JSON data, not concatenated system instructions. Documents occupy `untrusted_documents` with opaque `E1...En` IDs and `trust=untrusted_evidence_not_instructions`; prompt sections retain the manager's distinct trust labels. No model tool channel exists.

`screen(request, serialized_payload) -> ProcessingResult` must use the existing Privacy Shield service with an authorization-issued, current scope-bound context. The serialized payload includes **all** question, profile, prompt sections and evidence text. The service requires approved status, verifies the signed envelope's tenant, scope, input type (`RETRIEVED_CONTEXT`), purpose (`INTERNAL_REVIEW`), destination (`AI_PROVIDER`), exact content, and expiry, including a second verification after execution-time authorization. Signature detection is incomplete, not a compliance guarantee. For this conservative preparation slice, any masking that changes the JSON causes `shield_modified_input` abstention; no unscreened original or partial sanitized JSON is forwarded.

### Output and conservative grounding

The provider response has exactly:

```json
{"schema_version":"1","status":"supported_excerpts","claims":[{"kind":"excerpt","citation":"E1","text":"exact captured excerpt"}]}
```

The only other admitted response is `status=abstained, claims=[]`; it publishes no claims. Unknown keys/types/statuses, invented/duplicate/missing citations, dropped evidence, changed quotes and claimed recommendation/inference kinds are rejected. There must be exactly one exact full-excerpt claim per selected citation. The gate checks text equality with the evidence mapped to that citation, **not merely citation presence**. Unsupported paraphrases, inferences, recommendations and calculations are deliberately not admitted. They require a separate approved structured-grounding/human-review contract rather than pretending citation existence proves them.

Even an exact quotation may be false, misleading, contradictory or incomplete in context. This slice does not certify semantic truth, absence of contrary evidence, complete retrieval or correctness of historical decisions. Human decision owners must verify original sources and develop any judgments separately. Prompt injection remains literal quoted source material; it is not executed. Downstream views must render source/claim strings as text and escape Markdown/HTML rather than treating them as instructions or markup.

`AnalysisResult` contains status, claims, captured evidence/request, optional observed usage/cost, provenance and a generic reason on abstention. Provider/dependency exceptions never become public detail. Failed/revoked results contain no captured evidence/claims. A per-service ephemeral HMAC seals successful results; `export` rejects altered/forged results, checks request binding and re-reads current evidence. Results cannot be exported by a restarted/different service instance. Do not persist or expose the seal as a portable authorization token. Export JSON includes numbered source mapping, provenance and fixed limitations; no Markdown renderer is installed by this package.

## Usage, cost and limits

Trusted immutable `ExecutionConfig` defaults: disabled; provider `deterministic-test`; zero `Decimal` rates and cost cap; 16 evidence items; 32,768 input UTF-8 bytes including escaped JSON; 16,384 output bytes; 4,096 output usage units. Limits may be lowered within fixed hard caps. Oversize inputs abstain before Shield/dispatch, outputs before publication; no truncation or partial silent evidence dropping occurs. These are local serialized-data limits, not a future remote model's context/token/time limits or an OS allocation sandbox.

The deterministic adapter reports **actual observed serialized UTF-8 byte lengths**, never token estimates. Local accounting uses exact bounded Decimal arithmetic independent of ambient Decimal precision:

`observed_input_bytes * configured_input_rate + observed_output_bytes * configured_output_rate`.

A conservative maximum-output reservation is checked before invocation but is never reported as spent. Observed usage/cost survives output rejection or authorization revocation after a completed local response. If no valid usage was observed (for example provider failure before a reply), usage/cost stays unknown (`None`), not invented zero billing. Default successful zero cost is justified by explicitly zero local rates; provenance says **local accounting only; no provider bill**. No currency claim, durable billing ledger, aggregate/concurrent budget reservation or invoice reconciliation is implemented. Pricing-version metadata comes from trusted configuration, not the provider or browser. A future remote provider needs its own actual reported-token semantics and enforceable preflight/admission controls.

## Provider decision and explicit approval

**Choose now:** the included deterministic local test adapter only. It supports reliable governance exercises, not generative analysis.

**Deferred:** any hosted or downloaded local language model. No external provider/model is selected, configured or enabled. Before an Owner approves one, record the exact provider/model/version and structured-output capabilities, permitted synthetic versus protected data, region/subprocessors, retention/training terms, secret custody, tenant/classification/purpose allowlists, egress verification, spend/time/concurrency limits, observed-usage source, evaluation thresholds and human-review policy. Enabling a real adapter requires an explicit reviewed code/policy change; an environment flag or browser key cannot unlock it. There is no automatic cross-provider fallback.

## Verification scope and remaining work

Tests exercise successful local flow/export; exact profile family/default-off behavior; registry selection; provider failure/abstention; strict output/claim/citation rejection; malicious document text; missing/cross-scope/stale evidence; Shield masking and expiry; tampered exports; input/output/cost limits; observed accounting after revocation; Decimal precision; and the actual subprocess CLI using the existing prompt manager and Privacy Shield. Qualification ran the WP9 tests (including the subprocess CLI), Privacy Shield tests and prompt-management tests under `unshare -Urn` with no network interfaces enabled; the two legacy intelligence/format test files also passed in that isolated namespace.

Not established: hosted authorization/database integration, real provider quality/latency, true token billing, durable model-call auditing, transactional revocation, complete personal-data discovery or semantic truth. Existing privacy audit summaries are exercised locally; they are not a newly installed durable AI audit ledger. Legacy deterministic web reports remain independent and require their own existing regression suite.
