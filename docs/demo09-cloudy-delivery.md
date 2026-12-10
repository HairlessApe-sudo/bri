# DEMO-09 delivery (Cloudy) — 10 December 2026

Branch `cloudy/bri-demo09-delivery`. Starts at `4606b9e` (Hermes: directory/eligibility). That descends linearly from `aa092e4` → `b63646d` (Cloudy overnight) → `969efdc` (morning candidate, Auth client fix) → `c7c4e58` (recovery procedure). No live system was changed.

## Delivered and qualified locally

**Customer lifecycle.**
- `db/iam_changes/0006_customer_lifecycle.sql` is a separate extension. It is not part of the accepted `b7dd8389…` manifest, which is still byte-identical.
- API:
  - `POST /v1/platform/customers`
  - `POST /v1/platform/customers/{tenant}/activation`
  - `POST /v1/customer-administrator/confirmation`
- Same-origin route handlers and UI: create → prepare (existing) → each administrator confirms their own access → activate. Lifecycle steps are shown on the customer page.
- How it is enforced:
  - Exact customer-root authority.
  - Minimum of two eligible administrators, enforced by the existing immutable activation trigger.
  - Platform authority carries `platform:client_admin:manage` only, with no knowledge permission.
  - Preparation needs no target authentication. Eligibility requires the target's own aal2/TOTP sign-in and expires 15 minutes after that TOTP.
- Held twice: `BRI_CUSTOMER_LIFECYCLE` (API) and `BRI_UI_CUSTOMER_LIFECYCLE` (UI).

**Lifecycle qualification.** `tests/demo09_customer_lifecycle_pg.py` passes 36 checks on disposable PostgreSQL 16 through the real HTTP endpoints.
- The replay covers the repo baseline plus IAM 0001–0006. The 4 untracked AM7 files are shimmed (3 names, PUBLIC revoked).
- **Binding PG17 AM7 replay still required:** Hermes's `tests/demo09_iam_pg17.py` extended with 0006.

**Independent security review.** 3 should-fix items and 4 notes, all fixed. The re-review verified them, and the remaining S3 issue was fixed and tested in `700f6ac`.

**By-design finding.** Creating a customer adds the creator's customer-root authority, and the existing binding-change revocation then ends the creator's sessions. The UI says to sign in again. I did not weaken this.

**Performance.**
- `bri_app`-only connection pool, opt-in with `BRI_DB_POOL=qualified`.
- Per-request checks need fewer round trips.
- `tests/demo09_pool_pg.py` passes 8 checks: isolation and reset, no cross-tenant leakage over 60 alternating requests, RLS on reuse, rollback, exhaustion fails closed, mass-termination recovery, revocation, privileged login refused.

**Lab measurement.** `tests/demo09_pool_latency_bench.py`: TLS + SCRAM, ~30 ms RTT, principal + session check per protected request.

| Variant | Median |
|---|---|
| Baseline | 1,031 ms |
| Fewer round trips | 816 ms |
| Pooled + fewer round trips | 453 ms |

That is about −580 ms per protected request. These are lab figures, not production: **the Owner's live `[BRI_API_TIMING]` numbers are still needed** for the before/after at localhost:3104.

**Authentication abuse.** Supabase CAPTCHA (Turnstile) token support and a login cooldown, inactive until configured. The plan is in the deployment document.

**Verified hosting state.** The Vercel `bri` project already exists, is Git-linked, has no environment variables and **auto-builds Previews on every push** (see the deployment document).

**Tests.** Web: 361 passed, 0 failed, 4 skipped. Typecheck clean; production build OK. Python: 1,027 run, one known failure in the operator CLI's private check (sandbox runs as root).

## Not done / blocked

- **Recovery:** waiting for the Owner. Steps 1–3 were sent this morning (passfile, read-only profile check, archive authorization question). No answer has been received.
- Live Knowledge Base journey: needs the held 14-file ingestion rollout (`docs/demo06-rollout-readiness.md`) plus NL-03/13/15 mapping. Exact facts:
  - Hashes match the manifest: NL-03 `6300cf51…8a85`, NL-13 `06a63e45…5d86`, NL-15 `233e0567…becd`.
  - All 3 rows of each file belong to `org-noordlicht-public-team`.
  - Classification is `operator-mapping-required` (not yet mapped).
  - Effective 2026-12-01, review 2027-03-31.
- AI analysis:
  - The provider registry accepts only the deterministic adapter; execution is disabled with a zero cost cap; there is no HTTP route.
  - A real provider needs: an adapter, a tenant privacy-shield policy for `ai_provider`, a cost cap (`max_input_bytes` 32 KB, `max_output_units` 4,096, 16 evidence items) and a route. Each part needs separate approval.
  - Cost per analysis is bounded by those caps times the chosen model's rates.
- Not attempted: Railway and Supabase settings (no read access here); provider account creation.

## Approval queue (each separate; nothing executed)

| # | Approval | Exact scope | Prerequisite |
|---|---|---|---|
| R1 | Private read-only `bri` schema+data archive and disposable PG17 restore | Hermes's `operations.py backup` / `rehearse-recovery`, service `bri-demo04-owner` | Passfile restored privately |
| A | Create login `bri_customer_admin_api` only | NOLOGIN→LOGIN, NOINHERIT, no memberships; password via private prompt | R1 receipt passes |
| B | Apply accepted manifest `b7dd8389…` (0003, 0004 prepare, 0004 readback) | Hermes's installer, unchanged | A |
| B2 | Apply 0005 directory, then 0006 lifecycle, then re-run `0006_customer_lifecycle_readback.sql` | Separate review of each; PG17 AM7 replay with 0006 first | B + independent review (done for 0006) |
| C | Runtime enablement | API: `BRI_CUSTOMER_ADMIN_DATABASE_URL`, `BRI_CUSTOMER_LIFECYCLE=qualified`. UI: `BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` | Fresh committed privilege readback |
| P1 | Enable `BRI_DB_POOL=qualified` on the 3104 candidate | Local runtime only; compare `[BRI_API_TIMING]` before/after | none (local) |
| O1 | Confirm the account roster | Noordlicht: `blackravenstudios@outlook.com`, `ray.fluffy@outlook.com`? Black Raven Studios: which two mailboxes? | Owner decision |
| O2 | Create the two customers through the UI | Noordlicht already exists (`tenant-synth-noordlicht`); create `tenant-black-raven-studios` | C |
| O3 | Provider invitations / accounts | Supabase invite for the confirmed mailboxes; the Owner completes passwords and TOTP privately | O1 |
| O4 | Prepare administrators | Customers → customer → prepare, using their Auth user IDs | O3 + C |
| O5 | Confirmation and activation | Each administrator signs in and confirms; the platform admin activates within 15 minutes | O4 |
| O6 | Operational permissions and knowledge grants | Customer administrators assign roles and grants (existing user administration) | O5 |
| K1 | 14-file ingestion schema rollout | As in `docs/demo06-rollout-readiness.md`, steps 1–7 | R1-equivalent backup |
| K2 | NL-03/13/15 load, classification mapping, separate reviewer, publication, record + source-version grants | Hermes item 6 | K1 + O6 |
| H1 | Railway API service | EU West, auto-deploy off, variables per the deployment document | none |
| H2 | Reuse Vercel project `bri` | Root `web`, Node 22.x, `dub1`, variables; ignore build for non-release branches | none |
| H3 | Supabase redirect URL `https://bri.brstudios.nl/**` | Auth URL configuration | H2 |
| H4 | Supabase CAPTCHA (Turnstile) + sign-in rate limit; Vercel `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` | Prerequisite for public exposure | H2 |
| H5 | DNS `bri` CNAME at the active DNS provider (rzone.de nameservers) | DNS only | H2 |
| G | Push `cloudy/bri-demo09-delivery` | **Triggers a Vercel Preview build** (SSO-protected) | Review |
| AI | External AI | Provider, adapter, policy, cost cap | Separate |

## Shortest route to the hosted demo

1. R1, then A, B, B2 and C.
2. O1, then O3 → O4 → O5: Noordlicht is activated and its customer workspace can be entered.
3. In parallel: H1 + H2 + H4 (+ H3, H5) for the platform journey.
4. For Knowledge Base and Decision Support with live evidence: K1 → K2 → O6.

The critical path is the Owner's recovery step and the account roster.
