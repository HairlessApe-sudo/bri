# DEMO-13 — Operational delivery packet

Supersedes the scenario and installation sections of `docs/demo12-demonstration-readiness.md`.

## 1. Candidates

| | Revision |
|---|---|
| PostgreSQL 17 binding qualification candidate | `b0db4eb818a5d9bd1e836bb771663a9d64bc5aee` (DEMO-12) |
| Frontend + backend candidate (this packet) | head of `cloudy/demo13-delivery` (see final report) |

DEMO-13 changes no file under `db/`, no migration and no qualification harness, so a PASS for `b0db4eb` covers the
SQL in this packet byte-for-byte (`git diff b0db4eb..HEAD -- db tests/demo09_* tests/demo11_*` is empty).

## 2. Privacy Shield date correction

**Cause.** The BSN candidate pattern accepts any 8–9 digits with optional separators and pads 8 digits with a
leading zero before the 11-proof. `2027-03-31` → `020270331` passes the 11-proof (as does `2026-10-20`), so ISO
dates in 8 of the 8 CSV documents were replaced by `[BSN_REDACTED]`.

**Correction (`src/bri/privacy/detection.py`).** A candidate is treated as a date only when *all* hold:
it is written in a calendar layout (4-2-2 or 2-2-4 digit groups) with one consistent separator, it is a real
calendar date with year 1800–2199, and no identifier label (`BSN`, `burgerservicenummer`, `sofinummer`) precedes
it. BSNs are not written in those groupings. Everything else is unchanged: compact `20270331` remains masked
(an 8-digit BSN is indistinguishable), mixed separators and impossible dates remain masked, and the date-of-birth
detector is untouched. There is no numeric or date blanket exemption.

**Communicated limitation.** Each evidence item now reports which values were masked (`masked: {"BSN": 1}`);
the UI and Markdown/JSON reports say "1 value masked before processing (1 × possible BSN)".

**Citation integrity.** The evidence text returned with an answer is now exactly the text the provider received
(after masking), and every quote is verified against it twice: in the backend contract and again in the browser
parser, which rejects a finding whose quote is not in a cited source text.

## 3. Canonical domain

`bri-weld.vercel.app` is the project's automatically assigned production domain (it is the only
non-custom production domain; generated deployment URLs and the `bri-git-main-…` alias are separate and stay
behind Vercel Authentication). The Vercel connector has no operation to edit or remove an existing project domain.
Implemented instead: a host-exact permanent redirect in `web/next.config.ts`, only for `bri-weld.vercel.app`, to
`https://bri.brstudios.nl` (path and query preserved). Verified locally on a production build: that host → 308 to
the canonical URL; `bri.brstudios.nl`, `bri-git-main-…` and deployment hosts → 200 unchanged. Auth callbacks use
`BRI_WEB_ORIGIN=https://bri.brstudios.nl` (unchanged), so no callback depends on the alias. No team setting,
Vercel Authentication setting, Git setting or environment variable changes. Takes effect with the next
Production deployment from `main`. Optional immediate equivalent (Owner, dashboard): Project → Domains →
`bri-weld.vercel.app` → Edit → Redirect to `bri.brstudios.nl` (308).

## 4. Backend successor (Railway)

* Deployed `a08b38d` → successor = candidate head. `requirements.txt`, `Dockerfile`, `deploy/`, `api/`,
  `railway.json` are **identical** to `a08b38d`; only `src/bri` changes (platform insight reads, Ask BRI, Privacy
  Shield date fix). Same base image digest, same non-root UID 10001.
* Docker build could not be run here (Docker Hub is outside this workspace's network allowlist); Railway builds
  the unchanged Dockerfile. Python import and the full suite run on the same requirements.
* **Current hosted database** (0001–0029, 0044–0047, DEMO-07 bootstrap): every new path is flag-gated and
  touches no new SQL when off — `BRI_CUSTOMER_DIRECTORY`, `BRI_CUSTOMER_LIFECYCLE`, `BRI_PLATFORM_INSIGHT`,
  `BRI_AI_ANSWERS` absent → routes return 404 (unit tests). Session, workspace, knowledge read and edge-gate paths
  are unchanged.
* **Proposed extensions** (0003–0008 + 0009): PG16 isolated harness passes on this head (60 lifecycle checks,
  16 insight checks, including API compatibility through the restricted login); binding PG17 pending.
* Edge gate unchanged (`/live`, `/ready` open; all else requires `x-bri-edge-token`). No pooling.

**Deploy (after Owner confirmation of the reviewed head):** Railway `bri-app` → source commit = head →
one deployment → `/ready` 200 `database ok` → anonymous `/v1/me/workspaces` 404 (edge) → via Vercel
`/api/bri/v1/me/workspaces` 401 anonymous → Owner sign-in reaches workspace selection.
**Rollback:** redeploy `a08b38d` (no schema coupling; all new flags remain unset).

## 5. Database operation mechanism

| Factor | Finding |
|---|---|
| Connector permissions | Supabase connector refuses `execute_sql`, logs and keys for this session ("You do not have permission"). It runs SQL as the platform `postgres` role only, so it also cannot satisfy the installers' identity checks (`session_user = bri_migrator`). Not a supported path even if granted. |
| Database network | This cloud workspace reaches only an HTTPS allowlist; direct PostgreSQL (5432) is not a supported route. |
| Credentials | Exist privately in `BRI\.env.local` (`MIGRATION_DATABASE_URL` = postgres, `BRI_MIGRATION_ROLE_DATABASE_URL` = bri_migrator); read only by the installers, never shown. Claude does not read that file. |
| Execution environment / tooling | PostgreSQL 17 client tools, the AM7 reference files and the recovery evidence exist only in WSL; the device bridge cannot reach WSL. |

**Supported mechanism:** the Owner runs the pinned installer in WSL from a clean checkout of the reviewed
revision. The installer reads credentials from `.env.local` itself, refuses any digest other than the reviewed
one, and writes a log to `BRI\handover\` that Claude verifies. Claude does not claim it can execute hosted SQL.

## 6. Customer administration installation packet (for approval after the PG17 PASS)

* **Target:** project `bwqdyibvuecgthtatrtv`, database `postgres`, schema `bri`, direct host, TLS verify-full.
* **Installer:** `scripts/demo13/customer_admin_install.py` (`package` / `preflight` / `install` /
  `install-insight`). Order and transaction boundaries are asserted equal to the binding replay by
  `tests/test_demo13_installer.py`.
* **Core package digest:** `f959d4f9295c47b68ec75bab5e011e1810b4203386dd65774b529d4a0f66ff63`
  (0005 a44489cd…, 0006 c00093b5…, 0006 readback 052238f6…, 0007 c7316014…, 0008 fbb33c84…,
  0008 readback 419c5e68…). Preceded, if not yet present, by the accepted IAM manifest
  `b7dd838903d9668b2e04888c04ff0bcaef695ac04063a46fe2dd319f8012354c` (0003, 0004 + readback).
* **Separate 0009 digest:** `2dcc946a511c49b2e1692f2b2dd6a1701adcd742e28170f91f6ecc8d29b65a96`. Never a
  prerequisite; installable only after core.
* **Restricted role (Owner, before install):** login `bri_customer_admin_api` — LOGIN, NOINHERIT, no superuser /
  createdb / createrole / replication / bypassrls, no memberships in either direction, password set by the Owner.
  0004 refuses to install otherwise.
* **Recovery prerequisites:** a fresh application-only backup and isolated restore receipt taken immediately
  before installation (`ops backup` / `ops rehearse-recovery`), verified like the DEMO-09 evidence.
* **Preflight (read-only):** PG17, TLS, `bri_migrator` flags, completed platform bootstrap, exact AM7 checksums,
  accepted IAM manifest digest, restricted login, and installation state — only "nothing installed",
  "0003/0004 only" or "core complete" are accepted; any partial state stops.
* **Sequence:** [0003/0004 via accepted installer] → 0005 → 0006 → readback → 0007 → readback (0006) → 0008 →
  readback (0008); each file its own committed transaction (30 s statement timeout); readbacks after commit.
* **Failure:** stop at the first error; print state; do not retry; keep runtime flags off; reconcile against
  the readbacks before any further attempt.
* **Runtime enablement after a clean log:** Owner sets Railway `BRI_CUSTOMER_ADMIN_DATABASE_URL` (restricted
  login) → `BRI_CUSTOMER_DIRECTORY=qualified` → `BRI_CUSTOMER_LIFECYCLE=qualified` (one deployment); Vercel
  `BRI_UI_CUSTOMER_DIRECTORY`, `BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` = `qualified`.

Commands (WSL, repository root at the reviewed revision):
```
python3 scripts/demo13/customer_admin_install.py package
python3 scripts/demo13/customer_admin_install.py preflight | tee "/mnt/c/Users/black/Documents/BRS/BRI/handover/preflight.log"
python3 scripts/demo13/customer_admin_install.py install --approve-install f959d4f9… | tee …/handover/install.log
```

## 7. Onboarding sequence (hosted, after §6)

1. Verify Noordlicht: Platform Administration → Customers lists `tenant-synth-noordlicht` if it exists
   (directory read). If present, it is prepared/activated — never re-created.
2. Live creation demonstration: create a **new** fictional customer through the platform interface
   (proposed: "Gemeente Zuiderlicht (fictief)"), then BRS as internal test customer later.
3. Per customer, two administrator accounts (may be the same person, different accounts/mailboxes),
   prepared by the platform administrator; invitations only after roster approval.
4. Each customer administrator signs in, enrols TOTP (aal2), confirms; activation needs two eligible
   administrators; platform authority never substitutes for customer confirmation.
5. Customer administrator opens the workspace; knowledge permissions are granted to customer users, not to
   platform administrators.

**Roster for Owner confirmation (no accounts created):**

| Customer | Admin 1 | Admin 2 |
|---|---|---|
| Noordlicht (existing or prepared) | Owner-chosen mailbox A | Owner-chosen mailbox B |
| New demo customer | Owner-chosen mailbox C | Owner-chosen mailbox D |
| Platform administrator | existing `ray@blackravenstudios.nl` (unchanged) | — |

## 8. Knowledge Base installation dependencies (not 0048 + 0030–0040 alone)

Full sequence, existing pins preserved (`scripts/demo05/operations`):
1. Rollout ledger 33 → 45: `0048_demo04_ingestion_compatibility`, then 0030…0040 (manifest SHA
   `7dcd1ca3…`), each with the 0008 governance gate patch applied in the same transaction when 0008 is installed.
   0041 excluded.
2. Hosted boundary 45 → 47 (`scripts/demo05/hosted-extension.json`): `0049_0_hosted_ingestion_compatibility`
   (0a2e0fa4…), then `0049_hosted_ingestion_boundary` (1023329b…). **Required** for the hosted runtime: the
   hosted API and worker call only the `bri.hosted_*` wrappers created there.
3. Restricted logins (Owner): `bri_csv_intake`, `bri_csv_worker`, `bri_csv_reader`; for XLSX also
   `bri_xlsx_submitter`, `bri_xlsx_worker`, `bri_xlsx_reviewer`; catalogue `bri_classification_catalogue`.
4. Worker enrolment row per (worker login, tenant) — migration-owner custody.
5. Railway private volume (cost approval), mounted at `BRI_DEMO05_VOLUME_ROOT` owned by UID 10001 with `csv`/`xlsx`;
   flags `BRI_DEMO05_HOSTED_INGESTION_ENABLED`, `BRI_DEMO05_VOLUME_APPROVED`, `BRI_DEMO05_HOSTED_WORKER_ENABLED`,
   `BRI_DEMO05_GOVERNED_CSV_READ_ENABLED`, and the per-login DSNs.

**Retained gates (not bypassed):** publication and read-access grants are database-only custody
(`knowledge_record_access` / `knowledge_version_access`, migrator only, 0020) — there is no hosted writer, so
each publication + grant is a reviewed Owner custody step. XLSX publication writes separate tables
(`xlsx_record_access`); merging XLSX into the native read path (A18) and hosted readers (A15) remain closed, so
**XLSX knowledge is not visible to search or Ask BRI**. A19.3 sandbox qualification remains unverified.

**Smallest coherent knowledge set:** the 8 CSV documents only, each in its own unit (Ask BRI uses the exact unit):
policy NL-05, NL-11; public team NL-03, NL-13, NL-15; root NL-01, NL-09 (NL-07 information unit optional).
Publish and grant only these; XLSX documents are not needed for the demonstration questions below.

## 9. Demonstration questions (verified against the CSV documents and retrieval)

| # | Unit | Question | Evidence retrieved | Supported answer |
|---|---|---|---|---|
| 1 | Beleidsadvies (policy) | What budget envelope applies to the INT-01 integration pilot and how is it split? | NL-11, NL-05 | EUR 90000 = 60000 build + 15000 accessibility testing + 15000 contingency; 0.4 FTE separate; reserved 2026-10-20 for a conditional pilot, privacy and accessibility gates open |
| 2 | Beleidsadvies | Should we authorise the conditional integration pilot at EUR 90000, continue manual re-entry, or pursue full replacement? | NL-11, NL-05 | Option A keeps 180 duplicates; B fits the envelope conditionally; C EUR 240000 exceeds by EUR 150000 and was rejected 2026-09-15; director decides 2027-03-31 on NL-16 evidence |
| 3 | Publieke Dienstverlening team | Which controls must be rehearsed before the integration pilot to prevent duplicate requests and timestamp resets? | NL-15, NL-13, NL-03 | outage/replay/assisted routing rehearsal with checksums; stable submission key and idempotent replay (LL-02); controlled queue and one-day reconciliation |
| 4 | Gemeente (root) | What first-contact timeliness and duplicate-entry targets apply, and what may not be traded away? | NL-09, NL-01 | 80 → 90 % within five working days at 1200 requests; duplicates 180 → ≤ 60; stay within EUR 90000; privacy, accessibility and continuity controls not traded for the calendar |
| 5 | Beleidsadvies | What were the measured outcomes of the INT-01 pilot after launch? | NL-05, NL-11 | **Insufficient evidence**: the pilot is conditional and not launched; no outcomes exist in the pack |

Q5 depends on the model returning `insufficient_evidence` (the contract permits it, the documents contain no
outcomes, and invented outcomes cannot pass quote verification because no outcome text exists). A question with
no matching terms (e.g. "Which zoo animals arrived in Rotterdam last summer?") abstains before any provider call.
Changed from DEMO-12: question 4 previously relied on NL-04 (XLSX, not readable — see §8); all evidence is now
in the unit asked.

Exports (verified in tests and the browser harness): question, organisation unit, profile + version, AI or
deterministic origin + model, generation time, findings with citations and verified quotes, conflicts, missing
information, assumptions, human decisions, sources with version/sha256 and masking notes, limitations.

## 10. OpenAI API configuration (provider-independent adapter; nothing activated)

* **Adapter:** `GatewayProviderAdapter`, OpenAI-compatible `POST https://{host}/v1/chat/completions`,
  `response_format: json_object`, `temperature: 0`, streamed with a 64 KiB response cap. For OpenAI EU:
  host `eu.api.openai.com` with a key from an EU-residency project.
* **EU residency:** per project, chosen at creation, cannot be changed; offered to eligible organisations
  (contact OpenAI sales); +10 % for models released on or after 2026-03-05; Chat Completions cannot use
  `store=true` outside the US; system data (incl. the JSON schema) is outside residency.
* **Models (OpenAI list, USD per 1M tokens in/out):** gpt-6.1-terra 1.00/5.00, gpt-6-luna 0.10/0.50,
  gpt-5.6-luna 0.20/1.20, gpt-5.4-mini 0.75/4.50. Structured outputs and chat completions are supported in the
  EU region. Compatibility to confirm with the chosen model before activation: acceptance of `temperature: 0`
  (some reasoning models reject it) and `json_object`.
* **Server-side variables (Railway only, never Vercel/browser):** `BRI_AI_ANSWERS=gateway`,
  `BRI_AI_APPROVAL_REFERENCE`, `BRI_AI_EXTERNAL_EXECUTION` (= reference), `BRI_AI_GATEWAY_HOST=eu.api.openai.com`,
  `BRI_AI_MODEL`, `BRI_AI_REGION_NOTE`, `BRI_AI_GATEWAY_API_KEY`, `BRI_AI_INPUT_EUR_PER_MB`,
  `BRI_AI_OUTPUT_EUR_PER_MB`, `BRI_AI_MAX_COST_EUR=0.05`, `BRI_AI_DAILY_BUDGET_EUR=2`, `BRI_AI_PRICING_VERSION`.
  Vercel: `BRI_UI_AI_ANSWERS=gateway` (not secret).
* **Price configuration:** BRI accounts in UTF-8 bytes. A token is at least one byte, so setting
  EUR-per-MB = (USD per 1M tokens × FX × 1.10 residency) is a strict upper bound. Example gpt-6.1-terra at
  FX 0.95: input 1.05, output 5.23 EUR/MB → a 15 KB in / 3 KB out question ≤ EUR 0.032. Gateway mode refuses
  to start (503 on the route) if any rate or cap is missing or zero.
* **Limits:** input ≤ 32 KB, output ≤ 16 KB and ≤ 64 KiB on the wire, cost cap per question checked before
  results are shown; 45 s timeout; no retries.
* **Per-question cost:** reserved before the call at the cap and settled after; output over the cap is
  refused. Gap to close before activation: the request does not yet send a maximum output-token limit, so a
  runaway generation would be billed even though BRI discards it; and the system prompt (~2 KB) is not counted
  in input bytes. Recommended: add `max_completion_tokens` and include the prompt in accounting.
* **Daily budget and concurrency:** in-process reservation under a lock, so concurrent questions cannot
  exceed the cap together; it resets on restart/redeploy. Backstop required: an OpenAI project monthly budget
  and usage limit set by the Owner.
* **Timeouts/errors:** `provider_failed` with no upstream text; failure counts the full reserved amount.
* **Usage reporting:** bytes in/out, estimated cost and model per answer (UI + exports); OpenAI usage
  dashboard per API key for billing truth.
* **Emergency disable:** remove `BRI_AI_EXTERNAL_EXECUTION` (checked on every call) or set
  `BRI_AI_ANSWERS=off`; revoke the key in OpenAI.
* **Credentials:** API key only in Railway; never in Vercel, browser, logs or chat; adapter repr hides it.
