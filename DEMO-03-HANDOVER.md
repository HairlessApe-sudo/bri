# DEMO-03 handover

Status: deployable local candidate, not a deployed or live-authenticated application. DEMO-01 `33b4699` and DEMO-02 `baafe38` remain recoverable ancestors. Work is on `demo/demo-03`; no push or deployment has been authorised or performed.

## Backend and frontend

Preferred lane: existing FastAPI in the Railway Docker runtime, with the Next.js frontend on Vercel. No FastAPI rewrite. The API container is digest-pinned, non-root, uses the guarded accepted ASGI object, and has no implicit migrations, fixtures, workers or persistent storage. The existing public Supabase Root 2021 CA is included with a pinned fingerprint and process-scoped `PGSSLROOTCERT`; remote database connections require `verify-full`.

Vercel Python/Services remains a separate prepared alternative, not the selected rollout. Its generated binding has not been proved compatible with the application's strict backend-origin contract. The conventional lane uses `web/vercel.railway.json`, frontend root `web`, and private server-side `BRI_API_ORIGIN=<owner-confirmed backend HTTPS origin>`. Detailed runtime/storage limitations and exact owner commands: `architecture/demo-03-hosting.md`. Existing Railway account/service access and capacity are unconfirmed; no paid resources were created.

## Actual integration

The ordinary account page now independently requires completed provider MFA and native platform/customer admission and reads own identity with the exact admitted bearer. Platform Account navigation does not confer customer authority.

The ordinary Knowledge workspace uses the accepted organization, knowledge list, legacy validated-search, record detail and source provenance reads. Exact-scope selection filters displayed records/citations only: the legacy server search accepts `q`, not a scope parameter. Cross-scope generated answers are suppressed in that display. Explicit failures never fall back to fictional records. The existing organization/department reads remain protected. The fictional preview stays separate and unchanged.

Submissions and reviews identify their unavailable operations instead of inventing write success. Hosted writes are disabled, the proposals collection is not proxy-allowlisted, unified search migrations 0035/0036 are absent, and held publication/withdrawal functionality is not enabled. No migrations or privileges were changed.

Actual project `bwqdyibvuecgthtatrtv`: read-only restricted-role checks passed on PostgreSQL 17.11, with 33 verified migration checksums and all nonledger tables forced RLS. RLS-filtered zero rows do not establish global absence of grants. The frontend server helper reached the local candidate API and its real restricted database readiness check. This is not authenticated content retrieval or a hosted deployment.

## Authentication and Owner action

The prepared Auth UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`, password and TOTP were not changed. No real sign-in, appointment or native session was created in the hosted project.

The exact existing appointment operation is 0044 `bri.am7_execute(uuid,jsonb)`, `operation=appoint`, through `bri_am7_platform_executor`, bound to that exact Auth UUID. It requires real, fresh, request-bound infrastructure Owner consent/custody, a current verified native password/TOTP/session proof, a narrowly scoped single-use permit, correlated audit/readback and retirement. The existing AM8 helpers are offline-only; they are not a qualified live appointment command. That live ceremony remains a blocker, not an operator-ready deliverable.

Keep real authentication disabled. Conventional provider authentication does not establish immediate detection of every out-of-band credential, factor or provider-session change. The Owner must retain that gate or explicitly approve a separately specified and qualified conventional-development limitation before enabling affected access; this handover accepts no lifecycle risk and does not resume AM15. Platform appointment alone grants no customer knowledge access. Customer work needs separately authorised customer onboarding and scoped permissions.

## Remaining deployment actions

1. Owner confirms permitted Railway account/project/service, capacity and Vercel project/protection.
2. Owner authorises the exact development checkpoint push and private-development deployments; no current permission is inferred.
3. Configure the restricted database connection server-only, deploy the Docker API with authentication disabled initially, verify real HTTPS `/ready`, then configure the Vercel origin. Never use a workstation URL or add a PostgreSQL service.
4. From `web`, use the documented `vercel --local-config vercel.railway.json` lane after installing/authenticating the owner-approved CLI. Resolve the real appointment and authentication gates separately before enabling ordinary sign-in.
5. Verify the actual deployed application and approved authenticated access. Local fixture evidence is not a substitute.

## Verification

Frozen implementation tree: `d47cce044afe0aa8dd77f95ea7ecf78e0d428579`.

- Frozen frontend: 263 passed, one existing opt-in test skipped; zero failures. Optimized build and TypeScript validation passed.
- Frozen new backend focused checks: 14 passed, zero skips/failures.
- Private signed verifier/native-session/workspace/PostgreSQL integration: four passed, zero skips/failures. This uses synthetic identities and private PostgreSQL 16.2, not the prepared live account.
- Actual container build and dependency check passed. Read-only, network-disabled, non-root runtime: `/live` 200; unconfigured `/ready` and legacy `/health` 503; disabled workspace 404; protected organization 503. Expected denial behavior was checked against the actual API contract.
- Current built browser output: 23 JavaScript assets scanned, zero exact privileged configuration/password matches; values not logged.
- Focused own-account/readiness security review passed. Final bounded frozen-candidate review also passed with zero blocking findings (`final/review.md`); its explicit frontend auth-mode documentation suggestion is incorporated. Selected-scope refresh/revocation browser interaction coverage remains a nonblocking follow-up.

Evidence: `/home/black/.hermes/evidence/BRI/DEMO-03/final/` and `/home/black/.hermes/evidence/BRI/DEMO-03-auth-data/`. Subsequent closeout differs only in the handover, hosting instructions, and the standalone signed-HTTP test harness's optional pinned fixture port. Application/runtime inputs and inputs to the frozen frontend/backend focused suites are unchanged. The standalone optimized HTTP smoke also passed with matching build/runtime fixture configuration: platform own-account rendering, native denial, customer separation, exact bearer forwarding, MFA and provider-outage handling. Its initial blank-public-configuration build failed before authenticated assertions; that original diagnostic is preserved alongside the successful rerun in `/home/black/.hermes/evidence/BRI/DEMO-03-auth-http/`. Neither run contacted the real provider.

All production gates, the outstanding A19.2 finding, A19.3 HOLD, and AM15 suspension remain in force. No real customer data, deployment, hosted mutation, appointment, credential change, privilege change, additional database or protected-data AI egress occurred.
