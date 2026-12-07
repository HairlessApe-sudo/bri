# DEMO-07 revised M2 — Checkpoint B candidate available locally

2026-12-07. Workspace implementation is locally activated for Owner verification, not yet accepted as authenticated browser functionality. Hosted baseline and complete Checkpoint C are NOT delivered.

## Source and reuse

Base: `21a8366e2f4bc221c925c1aa089314fc4d952682` on `demo/demo-03`; accepted authentication baseline remains reproducible. Reviewed implementation tree: `0fa3a10589eb05286eeb944a58595a4cffb4576a`; archive SHA256 `b4ae2cff208392c193c29a85f16499bee8e3a1d773bce360e5092aff18ef24bc`. Delivery may add this document only beyond that tree.

Reused native ordinary admission, provider/MFA verification, native session validity, platform authority, customer usability, permissions and backend RLS; existing customer pages were moved without rewriting their operations. Existing platform overview and session-first sign-out retained. No SQL/migration, live account/customer mutation, invitation, bootstrap or credential change.

## Implemented

- Common authenticated Next layout establishes persistent shell around identity and workspace routes, using client-side links and a navigation-only workspace dropdown.
- Registry contains stable workspace identifiers, display names, scope and permission-filtered implemented navigation. Unimplemented Client Administration, Support and Audit workspace definitions stay hidden; these definitions are not live role grants, financial permissions or full products.
- Read-only `GET /v1/me/workspaces` shares admission with the existing singular endpoint; returns only current caller's usable customer scopes and effective navigation metadata. Platform authority alone returns no customer knowledge permissions. Old endpoint shape preserved.
- Request-scoped server-only acquisition deduplicates shell/page proof and workspace context. Bearer/client never become shell props. My Account uses the exact admitted bearer for provider-verified safe identity fields.
- Separate platform and customer route gates; account independent of customer membership. Customer pages currently require one explicitly usable customer scope, not an ambiguous multi-customer selection.
- Metadata refresh every 60 seconds and on focus/visibility is for UI only. It adds no native authorization cache or revocation delay. Every protected operation retains current provider/native authorization and RLS.

## Verification

Parent runs from frozen export: 59 Python tests passed, zero skips; 36 JS tests passed, zero skips. Production build and its TypeScript phase exit 0 in a private loopback-only network namespace, with no privileged credentials. Authenticated routes remain dynamically rendered. Actual optimized Next HTTP exercise: eight unauthenticated protected/MFA paths redirect to login; canonical bodyless Session POST401, cross-origin403. This is negative runtime coverage, not signed-browser acceptance.

Independent review PASS for exact tree, report `/home/black/.hermes/evidence/BRI/DEMO-07/review-m2-workspaces.md`: 6 focused Python, 7 actual disposable PostgreSQL/bootstrap tests, 13 JS and 3 private security probes passed. Reviewer independently compared 653 tracked regular-file contents to archive. No blocker. Limits: request-cache harness is not real RSC isolation proof; projected multi-customer permissions are navigation metadata only; response size is validated after text allocation, not as a streaming memory limit.

## Local activation

Local frontend: `http://localhost:3103`; backend: `http://127.0.0.1:8001`. Both run from the frozen reviewed export, not the changing development checkout. Existing restricted application configuration is retained: authoritative Supabase project `bwqdyibvuecgthtatrtv`, `bri_app`, verify-full TLS and existing CA. No credentials printed or copied into source. Prior backend8000 remains available as baseline fallback.

New backend `/live`200 and `/ready`200/database ok; both singular/plural workspace endpoints401/no-store without credentials. Frontend `/login`200; `/`, `/account`, `/platform-administration`, `/knowledge`307 to login without credentials. Process working directories read back against frozen export. First backend launch failed before DB access because shortened argv0 selected the wrong interpreter prefix; fixed launch uses the existing absolute venv interpreter as argv0, with no source change.

Owner authenticated browser continuity, dropdown/account/signout operation and current-role UI rendering remain UNVERIFIED. Existing accepted browser admission is evidence for the baseline, not this new shell. Owner can use the existing browser at3103; no bootstrap, credential reset, token extraction or recovery is required.

## Performance and remaining work

Initial measurements remain in `docs/demo07-checkpoint-a.md`: warm local authenticated SSR4.3–7.8s, DB connect median1655.826ms, native identity/permissions median2661.9465ms. Request-scope harness demonstrates one context/proof acquisition within a composed request, but this is not a measured browser latency improvement. No before/after authenticated navigation claim, provider-stage timing, real RSC remount/request-count proof or target achievement yet. No connection pool or weaker verification introduced.

Hosting remains blocked on existing provider account authentication, exact BRI targets and verified no-additional-spend capacity; no hosted URL or deployment. Required Owner action: privately authenticate existing Vercel/Railway accounts and allow target/capacity inspection; never share credentials in chat.

Checkpoint C platform user/role/customer mutations, guided onboarding and full administration remain outstanding. Any required schema extension must be independently qualified and separately approved before live installation. No live customer provisioning, actual invitations or activation authorized. Production security, recovery and authentication-abuse gates stay OPEN; held AM15/A19.3 not resumed.
