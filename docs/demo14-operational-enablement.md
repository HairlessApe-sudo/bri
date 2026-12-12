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

## 7. Continuation (14:36): tooling defect, connection mechanism, parser removal

**Tooling defect (recorded).** The DEMO-12 wrapper continued after `python3 -m venv` failed (no `ensurepip`), so
step 1 died on a missing module. Corrected for future runs: the environment is always recreated (`--clear`,
never reused), `pip` is verified, every pinned requirement version is checked, imports are verified, and the
run stops before any qualification step otherwise (`BRI_QUALIFY_PYTHON` selects the interpreter). This changes
no SQL and no harness; a binding PASS obtained with the earlier wrapper remains valid.

**Connection mechanism.** The installer no longer reads `.env.local`. It reuses the verified private libpq
service file validated by `scripts/demo05/operations/execution.py` (mode 0600, exact Supabase host/user pairs,
session pooler or direct host, port 5432, `verify-full`, absolute CA, private passfile, no options/defaults,
inherited `PG*` removed) and checks after connecting: database `postgres`, exact session/current user,
PostgreSQL 17, TLS. Services: `--owner-service bri-demo04-owner` (user `postgres.bwqdyibvuecgthtatrtv` on the
session pooler) and `--migrator-service` = the existing `bri_migrator` service (e.g. `bri-demo05-migrator`).

**Restricted login creation (not authorized yet).** Interactive `psql` (prepared 17.12) through the same service;
the password is typed only at the `\password` prompt and leaves as a SCRAM verifier:

```
T=$HOME/.local/share/bri-tools/postgresql17/root/usr
env -i HOME="$HOME" PATH=/usr/bin:/bin LD_LIBRARY_PATH="$T/lib/x86_64-linux-gnu" \
  PGSERVICEFILE="$HOME/.config/bri/pg_service.conf" "$T/lib/postgresql/17/bin/psql" 'service=bri-demo04-owner' -X
```
```
BEGIN;
SET LOCAL password_encryption = 'scram-sha-256';
CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password bri_customer_admin_api
SELECT rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
  FROM pg_roles WHERE rolname = 'bri_customer_admin_api';          -- t f f f f f f
SELECT g.rolname, m.rolname, a.admin_option, a.inherit_option, a.set_option
  FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
  JOIN pg_roles g ON g.oid = a.grantor WHERE r.rolname = 'bri_customer_admin_api';   -- supabase_admin | postgres | t | f | f
COMMIT;   -- only if both results match exactly; otherwise ROLLBACK;
```
Partial failure: everything is one transaction. Any error (role already exists, mismatched password entry,
unexpected result) → `ROLLBACK;` and nothing persists. If the role turns out to exist from an earlier attempt,
stop and report its readback; do not drop or alter it without review. The password is then stored by the Owner
in the private passfile/credential store and later in Railway `BRI_CUSTOMER_ADMIN_DATABASE_URL` (same host form
as the existing `DATABASE_URL`), never in chat or the repository.

**black-raven-parser removal.** No BRI dependency: no repository code, web/backend configuration or Vercel
variable references it; Railway `bri-app` has no variable or private-network reference to it (19 variables,
none parser-related); the only mention is the historical note in `deploy/BRI-BRSTUDIOS-DEPLOYMENT.md` that it
was left untouched. The Railway project `black-raven-parser` is still listed in the workspace (the service was
removed). No BRI functionality is affected.

## 8. Binding run of 0c3e6d5: 0008 diagnosis and correction

**Accepted from the 13:32 log (unchanged files, still valid):** recovery evidence; PG17 AM7 baseline (33 files,
checksums equal); amended IAM manifest `4323a11e…`; provider-grant compatibility; preparation and directory checks
(0003/0004, harness `tests/demo09_iam_pg17.py` unchanged since).

**Diagnosis.** 0008's fail-closed scan rejects any `bri` function that mentions both `governance_eligible` and
`min_emergency_admins` unless it is a patched `count >= minimum` gate or on its reviewed list. With the original
AM7 artifacts (SHA-256 verified against the baseline manifest; no credentials inside), three functions hit it —
none matches the `>=` gate pattern, so the patch cannot rewrite them:

| Function | Origin | Behaviour | EXECUTE |
|---|---|---|---|
| `bri.am7_noordlicht(jsonb, timestamptz)` (invoker) | AM7 0044 | one-off Noordlicht activation / recovery bootstrap: requires policy minimum = 2 and **exactly two** eligible accounts before activation | revoked from PUBLIC and `bri_app` (owner/migrator only) |
| `bri.am7_admin_execute(uuid, jsonb)` (definer) | AM7 0045 | single-use, Owner-permit administrator withdraw/replace/grant for Noordlicht; after replace/grant asserts exactly two eligible; **withdrawal has no count condition** | revoked from PUBLIC and `bri_app`; needs an `am7_permit` row and the retired executor login |
| `bri.read_am7_noordlicht_status(uuid, uuid, text, uuid)` (definer, STABLE) | AM7 0047 | platform-admin read-only aggregate: `meets-floor` / `below-floor` | `bri_app` (read-only, no authority) |

None gates suspension, revocation or an ordinary customer operation: the first is an activation precondition
(same category as the reviewed `guard_client_activation`), the second is an Owner-permit tool whose withdrawal path
is count-free and whose grant/replace result check is stricter (fail-closed), the third has no authorization
effect. The PG16 substitutes (stub `am7_prefix_matches`, no 0044–0047) did not contain them, which is why only the
binding run found it.

**Correction (no historical migration changed, scan kept).** In the 0008 scan, its byte-identical gate patch and
the 0008 readback, these three are exempt only when **both** the exact signature and the exact SHA-256 of the
stored body equal the accepted AM7 definitions, and the two executors remain non-executable by `bri_app`/PUBLIC.
Any changed body, new grant, other function or new gate still stops the migration. Bodies are verified unchanged
after 0008. Security effect: no privilege, gate or path is added or relaxed; the AM7 tools keep their stricter
two-administrator conditions; the governed 0005–0008 lifecycle remains the only route for degraded operation,
suspension and recovery. Recommended later (not now): retire the AM7 Noordlicht tooling once the governed lifecycle
is live.

**Fidelity.** The harnesses accept `BRI_AM7_REFERENCE_DIR` and then replay the original AM7 artifacts on any
server (non-binding, labelled `NOTE non-binding`); binding remains PostgreSQL 17 + the same artifacts. Claude keeps a
private, uncommitted copy, so AM7-faithful runs no longer need the Owner. On PG16 with the original AM7: lifecycle
64 checks (incl. AM7 recognition and 4 rejected variants), pool 8, 0009 16, AI controls 10 — all pass (non-binding).

**Changed files:** `db/iam_changes/0008_administrator_suspension_recovery.sql`, `…_readback.sql`,
`0008_governance_gate_patch.sql` (byte-identical gate), `scripts/demo05/operations/execution.py` (gate pin
`549f1b03…`), `tests/demo09_customer_lifecycle_pg.py`, `scripts/demo09/owner_qualification.sh` (optional reuse of
accepted recovery evidence).

**Digests:** IAM manifest `4323a11ec9a5dfedb1d28dc857454deddfb6fd118d50db78f1bfb2af30ec3644` (unchanged);
core 0005–0008 `b9663fbfc19584a109c226fbfdf0652d15e77351575d94f0532a566c420f532e`
(0008 `b443710c…`, 0008 readback `434947d2…`); 0009 `2dcc946a511c49b2e1692f2b2dd6a1701adcd742e28170f91f6ecc8d29b65a96`
(unchanged); AI controls `92cb609c852cb4c1feea19b5bb45edceb184e6c05bcc7e9775826c02586b80c1`.
