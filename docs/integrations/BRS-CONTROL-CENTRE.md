# BRS Control Centre → BRI integration contract

Status: 2026-12-05, DEMO-06R. Local API is running, shared restricted Supabase readiness is verified. Actual authenticated integration remains blocked. This document describes implemented contracts, not authorization to use them or proof of authenticated execution.

## Immediate dependency for Cloudy

DEMO-04's first platform appointment has not been executed. The designated account `ray@blackravenstudios.nl`, Auth UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`, must complete the supported supervised Owner ceremony before native platform admission. On 2026-12-05 the restricted read-only catalog observation found no `bri_am7_platform_executor`; installed ledger remains the exact original 33-entry appointment pin. Normal Supabase backend authentication was subsequently enabled locally under Owner direction. The appointment is now suspended after the reported password rejection; the unused temporary executor is retired (NOLOGIN, no BRI schema/function authority, no sessions/permit). Read-only checks verified the live frontend project/public key and exact confirmed account/verified TOTP; the historical failed password response code is still needed. The Owner connection also lacks the runbook governance-lock EXECUTE prerequisite. See `../demo06-authentication-blocker.md`. Supabase password/TOTP authentication alone is not BRI authorization.

There is also no implemented machine-to-machine identity contract. Appointing the human platform account does NOT create an integration principal or authorize unattended automation. Cloudy can implement configuration, health probes, typed client handling and explicit unavailable states now. Do not copy DB credentials, a Supabase admin key, or a human refresh token into Control Centre.

## Endpoints and versions

Local API: `http://127.0.0.1:8000`; frontend: `http://127.0.0.1:3103` (loopback only). These URLs are on the Windows/WSL workstation; `127.0.0.1` on the Mac Mini is not this workstation. No LAN exposure, tunnel or remote endpoint is configured/authorized by this contract.

Hosted API origin: UNAVAILABLE, not deployed/verified. Configure an exact reachable HTTPS origin once deployment is approved and read back. Do not substitute a fictional Railway/Vercel URL. Frontend server configuration uses `BRI_API_ORIGIN`; public Supabase configuration identifies only `bwqdyibvuecgthtatrtv`. Both local and hosted runtime must use that project. No operational alternative database.

API path version `/v1`; live OpenAPI `info.version` is `0.1.0`. `/openapi.json` is the native FastAPI contract, with exact request/response definitions in `components.schemas`. Registration does not prove enablement: several lifecycle methods are disabled adapters. Companion `BRS-CONTROL-CENTRE.openapi.json` captures the running disabled-auth API and preserves exact methods, query parameters, bodies and schemas; it is not the optional hosted-ingestion assembly contract.

### Service status (public)

- `GET /live`: HTTP 200 `{"status":"ok"}`; process only.
- `GET /ready`: HTTP 200 `{"status":"ready","database":"ok"}`; restricted DB readiness. Dependency failure is 503. It does not check platform appointment, auth enablement, workers, mail, storage, billing or provider recovery.
- `GET /health`: legacy database-readiness alias, not a new aggregate status service.

No existing fleet-wide platform metrics, customer inventory, worker-health or customer-creation HTTP endpoint was established. Do not infer platform health from preview rendering.

### Human native session and platform status

- `POST /v1/auth/session`: bodyless, exact provider bearer; returns 201 `{"status":"active","expires_at":"<ISO timestamp>"}` after native identity/session admission.
- `DELETE /v1/auth/session`: bodyless, returns 204 after confirmed native revocation.
- `GET /v1/me/workspace`: no selection parameters; returns either `{"workspace":"customer"}` or `{"workspace":"platform","noordlicht":{"activation":<native value>,"eligibility":<native value>}}`. Do not invent status enum values; consume the actual native response.
- `GET /v1/me/tenants`: `{"tenant_ids":["<explicit active tenant id>"]}`. Not an organization inventory or cross-tenant delegation.
- `POST /v1/auth/recovery/invalidate`: registered but production recovery-binding implementation is absent; not supported for Control Centre automation.

Source: `src/bri/api/app.py:784–920`. No platform/customer lifecycle REST commands are supplied by the existing AM7 operational SQL ceremony.

### Customer-authorized product surface

Existing native methods (exact models/query/body contracts in the companion OpenAPI):

- `GET /v1/organizations/structure`, `GET /v1/organizations/nodes/{node_id}`.
- `GET /v1/knowledge`, `GET /v1/knowledge/search`, `GET /v1/knowledge/{record_id}`, `GET /v1/sources/{record_id}`.
- `GET /v1/knowledge/proposals`, `POST /v1/knowledge/proposals`, `POST /v1/knowledge/proposals/{proposal_id}/decision`.
- `GET /v1/users`, `GET /v1/users/{id}`, `GET /v1/users/{id}/history`, `GET /v1/users/{id}/grants` are ordinary client-account administration, not provider/global account directories.
- `/v1/privileged-approvals` and `/v1/configuration` contracts are enumerated in the OpenAPI; permission/approval controls remain native. They are not platform provisioning interfaces.

Registered provisioning, activation, lifecycle, delegation and deactivation user adapters include disabled handlers. Registration must not be interpreted as executable onboarding. Optional hosted CSV/XLSX ingestion is default-off, requires the separately approved migration/runtime/storage/worker package and is not enabled on this local API. Unified A18 search, A15 reporting and held publication must not be enabled as an integration workaround.

## Authentication, authorization and tenant isolation

Normal protected requests use `Authorization: Bearer <exact Supabase access token>`. Existing verifier checks the designated issuer, provider acceptance, current verified TOTP/AAL2 and native account/session state. Start a native BRI session after ordinary password/TOTP; an original eight-hour application deadline is not extended by refreshing provider tokens. The accepted development limitation for already-issued sessions/out-of-band provider changes remains; it does not waive current MFA or native checks.

No `X-Dev-Identity`, arbitrary tenant header, browser-selected principal, service-role key or direct SQL is an integration credential. The server derives native identity and explicit memberships, applies native permission and exact-node/record/version grants, and uses protected transaction context plus forced RLS. A platform administrator is not automatically a customer reader or either customer administrator. Neither organizational hierarchy nor successful onboarding implicitly grants knowledge access.

Control Centre must not turn a single user's token into cross-tenant authority. Existing multi-tenant ambiguity/denial must remain a denial, not a client-selected tenant override.

## Customer lifecycle operations

Supported setup is currently a supervised operational procedure, not a remote API: unchanged first appointment (`scripts/demo04/owner-appointment.md`), reviewed customer preparation/verification (`scripts/demo05/operations.py`, `docs/demo05-operations.md`), and separately authorized AM7/AM8 onboarding/activation with two distinct eligible customer accounts. Intended Noordlicht accounts are `blackravenstudios@outlook.com` and `ray.fluffy@outlook.com`; the platform account cannot count. Invitation/mailbox qualification, consent, native onboarding, activation and explicit knowledge grants remain separate. No invitations, activation, permission grants or hosted seed were executed in DEMO-06R.

## Request/response and errors

Use the exact method, path, declared query keys and JSON schema from the captured OpenAPI. Preserve IDs and revision tokens as strings; do not normalize opaque IDs or guess scope. Session mutations accept no body. Do not forward arbitrary headers, URL aliases, target identities or tenant fields. Ordinary native error envelope is `{"detail":...}`; validation errors use the framework's declared validation schema. Some native auth errors include `x-bri-auth-outcome`; do not infer provider password failure from native admission denial.

Handle 400 malformed input, 401 missing/expired/inactive authentication, 403 missing native authority/MFA/eligibility, 404 unavailable/hidden resource, 409 native conflicts where declared, 422 schema validation, and 503 disabled/dependency-unavailable behavior. These are endpoint-dependent; do not assume every method emits each status. Unknown bodies fail closed. No blanket automatic mutation retry: idempotency/revision semantics are operation-specific, and a lost response may follow a commit. Never log tokens, passwords, codes, sensitive query terms or response data as generic diagnostics.

## Verification and limits

Executed locally in DEMO-06R: `/live` 200; `/ready` 200; `/login` and `/preview` 200; frontend-configured API origin reached `/ready`; project-pinned verify-full TLS connection as `bri_app` with no elevated role flags/membership; read-only migration ledger 33 rows with original ceremony digest. `/openapi.json` was retrieved from the running backend.

Not executed: real platform login, authenticated protected data retrieval, Control Centre-to-BRI connection from the Mac, hosted deployment, customer lifecycle, live ingestion or machine identity authorization. Private TCP PostgreSQL regressions are isolated qualification, not shared-project rollout.

## Decision request: unattended Control Centre access

Owner/architecture approval is required only if unattended access is needed. Specify: exact operations (recommend health-only initially), whether platform-only status or per-tenant data, identity issuer and credential custody/rotation/revocation, principal type, MFA policy distinct from human sessions, native permission scopes, explicit tenant binding, audit attribution, replay/idempotency and expiry, provisioning/retirement authority, and denial tests. Recommend keeping public liveness/readiness unauthenticated and withholding privileged automation until an explicit least-privilege model is approved. Do not implement unrestricted machine identities or shared DB access.

Short route to integration: consume service health now; complete supervised human appointment and real login; verify required existing status contract with that account; separately decide M2M only for concrete required operations; configure the verified HTTPS endpoint after no-spend hosting gates clear.
