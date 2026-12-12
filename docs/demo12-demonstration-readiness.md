# DEMO-12 — End-to-end hosted demonstration readiness

Branch `cloudy/demo12-demonstration` (fast-forward from `main` = `873188e`).

## 1. Status by stage

| Stage | Status |
|---|---|
| Public website, sign-in, MFA, CAPTCHA, sign-up disabled | **Hosted, verified anonymously (12 Dec)** |
| Platform Administration (directory, creation, preparation, activation, recovery) | Implemented · isolated qualification passed (PG16) · **awaiting binding PG17 run + installation of 0005–0008** |
| Platform insight 0009 | Implemented · isolated qualification passed (PG16) · awaiting PG17 run + installation |
| Customer workspace + Knowledge Base read/search/provenance | Hosted (baseline schema) · **no customer membership yet** (needs onboarding) |
| Knowledge submission → review → publication → access (customer-operated) | Implemented · **needs ingestion lane 0048 + 0030–0040 installed** |
| Ask BRI (natural-language questions, cited answers) | **Implemented and tested in this revision** · default off · deterministic test mode and external provider mode behind gates |
| Intelligence reports (Markdown / JSON) | Implemented for Ask BRI answers and for the existing deterministic briefs |
| Genuine AI inference | **Awaiting Owner authorization of a provider** (section 6) |

## 2. Database installation packet (core onboarding)

**Target:** Supabase project `bwqdyibvuecgthtatrtv`, database `postgres`, schema `bri`. No new project.

**Manifest (sha256, first 16):** `0003_customer_identity_reader` 76ae3a03…, `0004_prepare_initial_customer_admins` 07d57e05…,
`0004_customer_admin_readback` c3fd032a…, `0005_customer_directory` a44489cd…, `0006_customer_lifecycle` c00093b5…,
`0006_customer_lifecycle_readback` 052238f6…, `0007_administrator_governance` c7316014…,
`0008_administrator_suspension_recovery` fbb33c84…, `0008_..._readback` 419c5e68…, `0008_governance_gate_patch` 972147a2….
Full digests: `sha256sum db/iam_changes/000[3-8]*.sql` at the qualified revision. Accepted IAM manifest `b7dd8389…` unchanged.

**Privileges:** `postgres` owner session for the owner-reader function (0003), `bri_migrator` for everything else;
runtime uses the restricted login `bri_customer_admin_api` (NOINHERIT, function EXECUTE only). No new role beyond it;
creating that login and setting its password is an Owner credential action.

**Recovery prerequisites:** a fresh application-only backup and an isolated restore receipt, verified by
`scripts.demo09.verify_recovery_evidence` (as in DEMO-09), taken immediately before installation.

**Sequence (each file one transaction, readback committed immediately after):**
1. `customer_iam_install` (0003, 0004 + readback) — existing pinned installer; refuses partial state.
2. 0005 → 0006 (+ readback) → 0007 → 0008 (+ readback). 0008 ends with the governance gate patch (byte-identical).
3. Readbacks must return without error; any failure stops the sequence (no retry of a partially applied file;
   reconcile against the readback first).

**Runtime enablement (after readbacks pass):** Railway `BRI_CUSTOMER_ADMIN_DATABASE_URL` (restricted login, Owner sets
secret) → `BRI_CUSTOMER_DIRECTORY=qualified` → `BRI_CUSTOMER_LIFECYCLE=qualified`; Vercel `BRI_UI_CUSTOMER_DIRECTORY`,
`BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` = `qualified`. Connection pooling stays off.
Optional afterwards: 0009 + `BRI_PLATFORM_INSIGHT` / `BRI_UI_PLATFORM_INSIGHT`. 0009 is never a prerequisite.

**Binding qualification (one Owner command in WSL; writes its log to `BRI\handover\` for Claude to read):**
`REV=<revision> bash /mnt/c/Users/black/Documents/BRS/BRI/scripts/demo12/owner_wsl_qualification.sh`
(after `git -C /mnt/c/Users/black/Documents/BRS/BRI fetch origin`).

## 3. Backend successor (Railway)

Deployed: `a08b38d`. Successor: this branch's revision. Changes since `a08b38d` are all default-off:
0009 reads (`BRI_PLATFORM_INSIGHT`), Ask BRI (`BRI_AI_ANSWERS`, default `off` → route returns 404), DEMO-10/11 web-only
work. Edge gate, `/live`, `/ready`, Supabase verification, native authorization and RLS paths are unchanged; no new
dependency (httpx already pinned). Starts against the current hosted schema because every new path is gated and
reads only functions that do not exist yet when its gate is off.

**Plan:** Railway service `bri-app` → set source to the successor commit (one deployment) → health `/ready` 200 →
anonymous edge checks 404 → Owner sign-in → `/v1/me/workspaces` 200. Rollback: redeploy `a08b38d`. Requires Owner authorization.

## 4. Knowledge Base — shortest route

The hosted baseline already serves authorized reads, search and provenance, but knowledge read grants are
database-only maintenance there; customer-operated submission, review, **separate** publication and access
grants come with the pinned ingestion lane: prerequisite `0048` then `0030`–`0040` (11), applied by the existing
rollout (`scripts/demo05/operations`) with the governance gate patch inside each transaction.

Sequence after onboarding + lane installation: select Noordlicht and exact unit → upload NL-01…NL-16 (manifest
order, CSV first) → worker processes → classification/metadata mapped from `demo/noordlicht/classification-mapping.proposed.json`
→ reviewer approves (different account; same human allowed) → separate publication → exact access grant to the
reader → search → record → source provenance. Review never publishes; publication never grants access.

## 5. Ask BRI (implemented in this revision)

Server: `POST /v1/intelligence/answers` → `read_authorized_knowledge` (the single read boundary, before any
context) → exact-scope check → ranking → `AnalysisService` (fresh re-authorization at every stage, Privacy Shield
screening with signed envelope, size/cost caps, egress approval) → strict `answer-v2` contract: every finding cites
1–4 supplied documents and carries a quote verified verbatim in them; conflicts need ≥2 citations; gaps, assumptions
and human decisions are separate; `insufficient_evidence` is first-class. Invalid output is withheld, never partially
shown. Documents are labelled untrusted data. When the Shield masks values (e.g. BSN-like numbers), only the masked
text is sent and quotes are verified against it. Web: dedicated guarded route, strict re-validation, Ask panel on
Intelligence with AI / deterministic labels, evidence links, Markdown/JSON report export.

## 6. AI provider — Owner decisions to enable genuine inference

1. **Provider and route:** recommended Vercel AI Gateway (`ai-gateway.vercel.sh`, OpenAI-compatible; already the
   adapter's wire format) or a direct EU-hosted provider endpoint. A ChatGPT/Claude subscription does not cover API use.
2. **Model** (exact id), **data region** note, and an **approval reference** (e.g. `OWNER-AI-2026-12-01`).
3. **API key** (Owner sets as a Railway secret; never in chat).
4. **Spending:** per-question cap `BRI_AI_MAX_COST_EUR` (proposal 0.05) and daily cap `BRI_AI_DAILY_BUDGET_EUR`
   (proposal 2.00); rates from the provider price list in EUR per MB of request/response bytes. A demo question sends
   ≈5–15 KB and receives ≈1–3 KB; at typical mid-tier model prices that is well under €0.05 per question, so a
   one-hour demo stays below €2. Synthetic data only.
5. **Data handling:** synthetic Noordlicht data only; provider must not train on API data; Privacy Shield stays on.

Railway variables: `BRI_AI_ANSWERS=gateway`, `BRI_AI_APPROVAL_REFERENCE`, `BRI_AI_EXTERNAL_EXECUTION` (= the same
reference; removing it stops egress immediately), `BRI_AI_GATEWAY_HOST`, `BRI_AI_MODEL`, `BRI_AI_REGION_NOTE`,
`BRI_AI_GATEWAY_API_KEY`, `BRI_AI_INPUT_EUR_PER_MB`, `BRI_AI_OUTPUT_EUR_PER_MB`, `BRI_AI_MAX_COST_EUR`,
`BRI_AI_DAILY_BUDGET_EUR`, `BRI_AI_PRICING_VERSION`. Vercel: `BRI_UI_AI_ANSWERS=gateway`.

## 7. Demonstration scenario (Noordlicht, synthetic)

Unit: Beleidsadvies (policy) once NL-01…NL-16 are published there. Evidence references are pack labels.

1. *“What budget envelope applies to the INT-01 integration and how is it split?”* — NL-11 (EUR 90000 = 60000 build +
   15000 testing + 15000 contingency), NL-05 (reserved for a conditional pilot, not an award). Shows quotes + gates.
2. *“Should we authorise conditional INT-01 at EUR 90000, continue manual entry, or pursue the EUR 240000 replacement?”*
   — NL-04/05/08/09/10/11/13/16. Expected: gated pilot; replacement is EUR 150000 above the envelope; 0.4 FTE capacity is
   not cash savings (NL-13). Shows risks, human decision, distinction evidence vs recommendation.
3. *“Which controls must be ready to cut duplicate entries from 180 to at most 60 without losing original receipt
   times?”* — NL-03/04/07/08/09/12/15. Shows dependencies and owners.
4. *“How far is the timely-handling rate from its target?”* — NL-04 (960/1200 = 80%), NL-09 (1080 target). Shows that
   arithmetic is reported from the documents, with the gap of 120 left for a human to confirm.
5. *“What were the measured results of the INT-01 pilot?”* — **must return insufficient evidence**: the pack contains
   targets and plans only, no outcomes (README: “not achieved pilot outcomes”).

Why BRI rather than a chatbot: answers are limited to governed, published knowledge the user may read; every claim
cites a versioned source with a verified quote; profiles make reports consistent; gaps and human decisions are explicit.

## 8. Execution environment

- **Main publication:** refused by Claude Code auto mode (“Destructive or Unwanted Actions”); development branches
  publish normally. Resolution: allow `git push` to `origin main` in the session's permission settings, or push the
  revision yourself.
- **PostgreSQL 17 binding qualification and recovery evidence:** the accepted tooling, the AM7 supplemental files
  (untracked in `~/.local/share/bri-dev-02-am15`) and the private evidence exist only inside WSL; the device bridge
  reaches the Windows BRI folder but not WSL (`\\wsl.localhost` refused). Resolution: the single script in section 2.
- **Supabase management (logs, settings, SQL):** this session's Supabase connector is refused for those actions;
  read-only checks were done through public endpoints. Railway and Vercel management work.
