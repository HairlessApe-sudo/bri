# DEMO-14 — Operational enablement and AI Gateway

## 1. Qualification

**Safety of the wrapper (confirmed from source):** disposable clusters only (temporary directory, private
Unix socket without TCP, or `127.0.0.1` with a self-generated certificate); no DSN, `.env.local` or credential
is read; PostgreSQL 17 binaries from `~/.local/share/bri-tools/postgresql17`, version 17 asserted in every
binding run; recovery verification opens three files read-only and prints only PASS lines, the project ref and
an abbreviated checksum; 0008 is replayed (the old step label said 0005–0007; corrected). Three harnesses connect
by socket directory only, so run with a clean environment to exclude inherited `PGHOSTADDR`/`PGSERVICE`:

```
env -i HOME="$HOME" PATH=/usr/local/bin:/usr/bin:/bin REV=<candidate> \
  bash -c 'cd /mnt/c/Users/black/Documents/BRS/BRI && git fetch -q origin && git show "$REV":scripts/demo12/owner_wsl_qualification.sh | bash'
```

**Material finding (provider role edge).** On hosted Supabase `postgres` is not a superuser; every role it creates
receives the provider-managed membership `<role> → postgres` (ADMIN true, INHERIT false, SET false, grantor
`supabase_admin`), already recorded for `bri_migrator` in `docs/demo06-governance-lock.md`. The accepted IAM
package rejected any membership on `bri_customer_admin_api` (0004 install guard; 0004/0006/0008 readbacks; 0006
install check), so 0004 would have refused to install on hosted. The harnesses created roles as a real
superuser and could not see it. Correction: each check now allows exactly that edge (same rule as the accepted
ingestion boundary 0049) and nothing else. The harnesses now model the hosted platform (bootstrap superuser
`supabase_admin`, provider edges on `bri_app`, `bri_migrator`, `bri_customer_admin_api`) and add negative checks
(INHERIT, SET, another member, a membership held by the login → all rejected). Reproduced: the old guard rejects
the hosted edge, the new guard accepts it.

Consequences: accepted IAM manifest `b7dd8389…` → **`4323a11ec9a5dfedb1d28dc857454deddfb6fd118d50db78f1bfb2af30ec3644`**;
the PG17 run must use the new candidate (`b0db4eb` no longer covers the SQL that will be installed).

## 2. Installation authorization packet (customer administration)

| Item | Value |
|---|---|
| Target | Supabase `bwqdyibvuecgthtatrtv`, database `postgres`, schema `bri`, direct host, TLS verify-full |
| Installer | `scripts/demo13/customer_admin_install.py` at the candidate revision (reads `BRI/.env.local` itself) |
| Restricted login (created by the Owner) | `bri_customer_admin_api`: LOGIN, NOINHERIT, no SUPERUSER/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS; only the provider edge; password set by the Owner, never shown to Claude |
| Accepted IAM manifest (0003, 0004 + readback) | `4323a11e…3644` |
| Core package 0005–0008 | **`d08fdc8cf061da130a79abc67ea55d096fb41ac0899e69f428483d9dd01caacb`** |
| Separate: 0009 platform insight | `2dcc946a511c49b2e1692f2b2dd6a1701adcd742e28170f91f6ecc8d29b65a96` (never an onboarding prerequisite) |
| Separate: AI Gateway controls | `12b7ed3299a807c27a76952b2277ed53c256d6d376569081cb046f3e88fddb8b` (only before paid inference) |
| Recovery prerequisites | fresh `ops backup` + `ops rehearse-recovery` (application archive), then `verify_recovery_evidence` on that folder; Supabase project backups/PITR confirmed by the Owner |
| Preflight (read-only) | PG17, TLS, migrator flags, completed bootstrap, AM7 checksums, IAM digest, restricted login, installation state, existing tenant ids (Noordlicht / BRS) |
| Sequence | [0003 owner, 0004 + readback] → 0005 → 0006 → readback → 0007 → readback → 0008 → readback; each its own committed transaction |
| Failure | stop at first error, print state, no retry, runtime flags stay off, reconcile against readbacks |
| Runtime enablement | Railway: `BRI_CUSTOMER_ADMIN_DATABASE_URL` (restricted login), `BRI_CUSTOMER_DIRECTORY=qualified`, `BRI_CUSTOMER_LIFECYCLE=qualified`; Vercel: `BRI_UI_CUSTOMER_DIRECTORY`, `BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` = `qualified` |
| Compatible Railway deployment | the candidate revision (flags off until the readbacks pass); rollback `a08b38d` |

**One reviewed WSL procedure (after the PG17 PASS and approval):** checkout of the candidate →
`ops backup` / `ops rehearse-recovery` → `verify_recovery_evidence` → `customer_admin_install.py preflight` →
`install --approve-install d08fdc8c…` → log to `BRI\handover\`. The Owner runs SQL only to create the login
(`CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT` then `\password bri_customer_admin_api` in `psql`, which
sends only a SCRAM verifier).

## 3. AI Gateway capability assessment

Reused, not duplicated: `AnalysisService` (authorization before context, fresh re-reads, Privacy Shield with
signed envelope, egress approval, evidence-verified contracts), `GatewayProviderAdapter`, `PROFILES`, Ask BRI.

| Requirement | State |
|---|---|
| Three customer modes | `bri.ai_customer_settings.mode ∈ {bri_ai, custom_ai, disabled}`; no row = disabled (extension `db/ai_changes/0001`, qualified on PG16, held for approval) |
| BRI AI centrally managed | platform configuration from Railway variables (provider, model, endpoint host, credential, region, limits, version); `bri.ai_platform_controls` for the switch and platform limits |
| Users see "BRI AI" | response carries `service: BRI AI` + configuration version only; provider/model never sent to the browser or exports |
| Restricted audit | each reservation row records tenant, principal, mode, provider, model, configuration version, reserved/charged, tokens |
| Custom AI | modelled (mode, opaque credential reference, endpoint host); requests answer `custom_ai_unavailable`; **never falls back to BRI AI** (checked in the database and the service). Executing customer endpoints needs a secret store and egress/SSRF architecture — not built |
| AI disabled | no provider contact; search, records, provenance and deterministic briefs unchanged; UI shows "AI is turned off" (neutral), distinct from "AI unavailable" (warning) |
| Provider policy before egress | customer mode → reservation → Shield → approval check, all before any byte leaves BRI |
| Platform/customer administration UI | not built (configuration is custody-only until a hosted admin surface is approved) |

## 4. Spending controls (implemented)

* **Output limit on every request:** `max_completion_tokens` (OpenAI; includes reasoning tokens) or `max_tokens`
  (other OpenAI-compatible gateways), 64–16 384, required; anything else rejects the configuration.
  `temperature` can be omitted (`BRI_AI_TEMPERATURE=omit`) for models that reject it.
* **Maximum cost reserved before sending:** (32 KB payload + system prompt + framing) × input price +
  output-token limit × output price — a strict upper bound because a token is at least one byte. A configuration
  whose upper bound exceeds the per-question cap is rejected at start.
* **Durable ledger:** `bri.ai_reserve` takes a row lock on the platform controls, checks the switch, customer
  mode, per-question, daily and monthly limits for the customer and platform-wide (open reservations count in
  full), then records the reservation — atomic across processes, restarts and redeploys (PG16: 10 concurrent
  requests from separate connections → exactly 2 reserved).
* **Reconciliation:** provider-reported tokens × prices (`settled`); no usage reported, timeout or unknown outcome
  after sending → the full reservation stays charged (`unknown`); only calls that never left BRI are released.
* **Emergency disable:** `UPDATE bri.ai_platform_controls SET inference_enabled=false` (next request), or remove
  `BRI_AI_EXTERNAL_EXECUTION` (checked per call), or `BRI_AI_ANSWERS=off`.
* Gateway mode refuses to start without the ledger (`BRI_AI_SPEND_LEDGER=postgres`) — no in-memory fallback.

Variables (Railway): `BRI_AI_ANSWERS=gateway`, `BRI_AI_SPEND_LEDGER=postgres`, `BRI_AI_PROVIDER`, `BRI_AI_MODEL`,
`BRI_AI_GATEWAY_HOST`, `BRI_AI_REGION_NOTE`, `BRI_AI_CONFIG_VERSION`, `BRI_AI_APPROVAL_REFERENCE`,
`BRI_AI_EXTERNAL_EXECUTION`, `BRI_AI_GATEWAY_API_KEY`, `BRI_AI_INPUT_EUR_PER_MTOK`, `BRI_AI_OUTPUT_EUR_PER_MTOK`,
`BRI_AI_MAX_OUTPUT_TOKENS`, `BRI_AI_OUTPUT_LIMIT_PARAM`, `BRI_AI_MAX_COST_EUR`, optional `BRI_AI_TEMPERATURE`.
Database (custody): platform switch and limits; per-customer mode and limits. Vercel: `BRI_UI_AI_ANSWERS=gateway`.

## 5. Ingestion package (prepared; not installed)

Order: ledger 33 → 45 (`0048`, then 0030…0040 with the 0008 gate patch in each transaction) → 47 (`0049_0`,
`0049`) → logins → worker enrolment → volume → flags.

| Login | Purpose | Can do | Cannot |
|---|---|---|---|
| `bri_csv_intake` | CSV submission and CSV review by the API | submit (+metadata), mark ready, status, review queue/detail/decision, classification selection | read raw jobs, publish, grant access |
| `bri_csv_worker` | CSV processing worker | next job, claim, complete, fail (enrolled tenants only) | submit, review, publish, alter enrolment |
| `bri_csv_reader` | governed CSV reads | read published CSV knowledge the caller may read | anything else |
| `bri_xlsx_submitter` | XLSX submission | submit (+metadata), mark ready, status, classification selection | review, publish |
| `bri_xlsx_worker` | XLSX processing worker | claim, complete, fail (enrolled tenants only) | submit, review, publish |
| `bri_xlsx_reviewer` | XLSX review | review queue/detail/metadata decision, classification selection | publish, grant |
| `bri_classification_catalogue` | classification catalogue administration | list, seed, create catalogue entries | knowledge content |

All: LOGIN, NOINHERIT, no elevated flags, no ownership, only the provider edge; each wrapper re-checks the session
login. **Storage:** one private Railway volume on the existing service (no second service, no replicas,
deployments cannot overlap), UID 10001, `csv`/`xlsx` subdirectories; the synthetic pack is < 1 MB; 1 GB is ample.
Railway bills volume storage at USD 0.15 per GB-month, so ≈ USD 0.15/month at 1 GB. Retention: originals are
immutable; no deletion protocol exists (operator gate), so keep for the demonstration period and back up the
volume with the database.

**Retained gates:** publication and read grants are database-only custody (0020) — recorded as a **commercial
release dependency** (customer-operated publication and access management through application workflows);
XLSX knowledge stays invisible to search and Ask BRI while the A18 read-path merge is closed. Demonstration: the
eight CSV documents, published and granted by the reviewed custody procedure.

## 6. Roster (for confirmation; nothing created)

| Customer | Tenant | Admin 1 | Admin 2 |
|---|---|---|---|
| Noordlicht (fictional) | `tenant-synth-noordlicht` — existence shown by the installer preflight; never re-created | Owner mailbox A | Owner mailbox B |
| Black Raven Studios (internal) | `tenant-brs` if present, else created live through the platform interface | Owner mailbox C | Owner mailbox D |
| Platform administrator | — | existing `ray@blackravenstudios.nl` | — |
