# DEMO-07 revised M2 — Checkpoint A baseline

2026-12-07. Owner explicitly accepted real ordinary password/TOTP admission to the protected platform dashboard. This commit preserves the exact working application plus bounded Session diagnostics BEFORE workspace/performance implementation.

## Authentication investigation closure

Observed Session bridge log: build demo07-session-diag-20261207-1, trace e75f92df-875a-4902-9484-def6c741bf3c, upstream HTTP201, backend request2318cd61-077d-4863-82bb-a39c52c38042, canonical origin and backend pin true. Protected / then /account returned200 and Owner visually confirmed dashboard. Between failed report and success no authorization correction, bootstrap replay, credential change or backend restart occurred; only safe bridge diagnostics were added. Historical403 remains UNIDENTIFIED. A different-origin credential-free probe reproduces an early403, but there is no evidence that this explains the Owner's prior failure. Do not invent that attribution or claim intermittent failure conclusively eliminated. Retain fixed-enum/boolean/UUID diagnostics; no tokens, cookies, headers, payloads or client-controlled strings are logged.

Focused diagnostic/auth JS tests:12 passed. Provider/native password/MFA and customer isolation controls unchanged. Bootstrap remains consumed and retired. Production authentication-abuse gate remains OPEN.

## Hosted baseline — BLOCKED, no hosted URL/deployment

Fresh observations: no installed provider CLI in PATH, no designated Vercel/Railway auth environment, no auth files at supported Linux/Windows provider-specific locations, no linked project metadata, no saved browser vault login. Vercel dashboard redirects to login; Railway shows Login. Thus account plan/capacity, current BRI project/service IDs and effective configuration are UNVERIFIED, not presumed exhausted or available. No deploy/resource/configuration/billing/n8n change was made.

Reuse web/vercel.json for separate conventional Next frontend, deploy/backend.py + reviewed non-root image for persistent FastAPI, existing shared Supabase and strict HTTPS BRI_API_ORIGIN. Root Vercel Services config remains an alternative only after actual current binding URL compatibility/ingress/protection/plan capacity is established. Official Services bindings are URL bases and skip the public protection pipeline; do not silently relax strict HTTPS-origin validation. Current native request-only baseline may fit Vercel Python, but persistent ingestion workers/storage do not automatically become serverless-compatible. No hosted frontend may point to a laptop/localhost or be described as a complete hosted application while backend is unavailable.

Smallest Owner unblock: privately authenticate existing accounts (no tokens in chat), identify existing dedicated Vercel Preview/web and Railway BRI API target, provide/permit read-only current plan/remaining included usage/renewal/overage/protection inspection. No-additional-spend must be established before deployment; subscription alone is insufficient. If existing Railway capacity cannot support the baseline, evaluate existing Vercel Python capacity and strict public HTTPS backend routing for native request-only operation. No new paid service, database, project, tunnel or n8n change.

Current official-domain search consulted: vercel.com/docs/services, services/bindings; docs.railway.com/pricing/cost-control, pricing/plans. Actual project capacity remains unknown regardless of general plan descriptions. Prior contracts/docs/demo05-hosting.md and docs/demo06-hosting-readiness.md are reused, not mistaken for current account observations.

## Initial measured local performance (not target acceptance)

Raw private receipt: /home/black/.hermes/evidence/BRI/DEMO-07/performance-baseline-20261207.json. Source is this pre-optimization working checkpoint. Running services warm; DB connection new per operation. Cold start not controlled. Nearest-rank p95 on small samples, not production distribution.

- /ready: n10, median1844.118ms, observed p952048.765ms.
- Restricted DB connect plus SELECT current_user: n8, median1655.826ms, p951844.352ms.
- Restricted native identity/permission resolution: n8, median2661.9465ms, p953072.715ms.
- Public login HTML: n6, median42.2945ms, p95110.748ms.
- Actual authenticated SSR logs: /4.3s (compile1232ms), /4.6s (compile14ms), /account4.8s (compile448ms), /7.8s (compile8ms). Not a controlled navigation trace; latter requests demonstrate time predominantly in application work, not compilation.

Password-to-MFA, MFA-to-session, provider token verification, browser request counts and layout remounting are not yet separately instrumented; do not infer them from timestamps containing human input delay. No target tokens or cookies extracted for performance automation. Hosted/cold/warm comparison unavailable until hosting access is restored. Engineering targets remain targets, not claims.

## Next

Continue local checkpointB while hosting is blocked: lightweight permission-driven workspace registry/dropdown, persistent My Account and shell, safe request-scoped deduplication and measured DB connection improvements. Current layout substitutes platform overview for every platform path; fix route composition without exposing customer pages. Any new privileged DB/read/write surface requires focused review and separate live schema approval. Financial/support access must not be inferred from generic administration. No M1 bootstrap/recovery repetition, held qualification, customer sends/activation or deployment spending.
