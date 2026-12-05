http://localhost:3103/login — verified canonical local application origin; platform appointment remains pending explicit approval and fresh request-bound consent.

# DEMO-06R handover — 2026-12-05

## Current authentication-blocker update (supersedes earlier setup/status snapshots below)

Appointment is not executed and the executor remains retired. The Owner completed new-factor enrollment, distinct fresh password/TOTP AAL2 proof, global logout and both ceremony refresh denials. Independent readback confirms exactly one new verified factor, old factor absent, unchanged identity/confirmation, and later fresh AAL2 sessions. Neither password nor TOTP needs another reset.

A live credential-free probe reproduced the browser blocker at the old 127.0.0.1 frontend origin: 403 Cross-origin request denied before authentication/FastAPI. The canonical `http://localhost:3103` origin passes that check (401 without credentials); login and preview are 200. No origin guard was weakened. The reported provider Session not found log cannot be precisely correlated without its timestamp/endpoint; current metadata does show successful fresh authentication.

Split-custody operational packets are prepared and passed 14 focused tests against a hosted-like non-superuser Owner observer and actual restricted custodian. Bounded independent review passed for final tree `b6fd257a2f91fcb9266ed6be28a50411ffdd96ac`, including the final CLI-guidance correction. See `docs/demo06-split-custody-appointment.md`. Rearming/permit execution still requires explicit privileged approval and new short-lived exact request-hash consent; no migration or broader authority is included.

The temporary executor was provisioned under explicit Owner authorization, then safely retired: NOLOGIN, no BRI schema/function authority, no active sessions, no permit, no consumption or platform appointment. The previous launcher now exits SUSPENDED; extra copied passfiles were removed. Role validity was unset, not independently time-limited. A further actual prerequisite is missing EXECUTE for the Owner connection on the runbook governance lock; no grants/workaround were applied. Do not execute the old restart/ceremony instructions as authorization to resume.

Current diagnosis and conditional private recovery: `docs/demo06-authentication-blocker.md`. New OPEN production gate: `governance/authentication-abuse-release-gate.md`. No reset, MFA change, repeated automated password attempt or broader hardening implementation occurred. Earlier details below describe their original checkpoint state, not newly completed authentication.

## Delivery identity

Development worktree: `/home/black/.local/share/bri-demo-01`.
Branch: `demo/demo-03`.
Recovered implementation/integration commit: `3390ef10a8a6756671c3c5de597e3c18aa6b021b`.
That exact commit was pushed and independently read back from `refs/heads/demo/demo-03`. Native Linux Git had no credential helper; existing Windows Git Credential Manager published the exact commit from the common object store, without checking out or modifying the original working tree. No main/force push. Later handover/readiness documentation is a separate increment; its exact delivery SHA and remote verification are recorded in `/home/black/.hermes/evidence/BRI/DEMO-06R/delivery.json` once published.

Original repository branches/files were not switched/reset/edited. The existing project virtual environment was reused and its missing isolated-test dependency `cryptography` installed. Next dev generated an untracked `web/AGENTS.md`; it is framework guidance, not recovered product source, and was left uncommitted rather than discarded.

## What is actually running

- Next.js on `127.0.0.1:3103`, Linux Node 26.12.1 from the existing supported user-local toolchain. Login and preview returned 200; browser rendering of actual login was observed.
- FastAPI on `127.0.0.1:8000`, existing project Python 3.14.9. `/live` 200; `/ready` 200 with database `ok`.
- Actual frontend readiness helper returns `ready` using configured backend origin. This does not claim an authenticated browser-proxy round trip.
- Supabase is the single authoritative operational development database: `bwqdyibvuecgthtatrtv`. Separate verify-full TLS connection confirmed session/current user `bri_app`, no elevated role flags, zero role memberships. No protected customer content was read.
- No operational local database, worker, Docker Compose stack, hosted backend or Vercel deployment was started. Docker daemon is accessible without sudo (29.1.3); it was inspected only.
- Backend auth is intentionally `disabled` pending the existing first-appointment gate. Supabase configuration is present; no credentials reset, MFA removal or account recreation.

Exact current URLs: login above; preview `http://127.0.0.1:3103/preview`; backend readiness `http://127.0.0.1:8000/ready`. These are workstation loopback URLs, not Mac Mini or public hosted endpoints.

## Checkpoints and acceptance limits

1. Local frontend/backend/shared database restored. Protected frontend communication remains unverified until real native login; do not interpret readiness as full authenticated checkpoint.
2. Actual platform login: BLOCKED, no real provider login or native authorization demonstrated. The existing permanent password/TOTP were untouched.
3. DEMO-05 recovery: COMPLETE candidate. All 46 archive files and three tracked diffs matched exactly. Both hosted-core findings independently closed for frozen tree `a96b6792300b24b617eb962e9991a090b1310ce3`; reviewed original guard/ACL preservation and SQL qualification remain intact. Coherent generated extension is aligned and isolated operational replay passes.
4. Rollout: exact source plan prepared, NOT executable/approved live packet. Appointment, real backup/recovery receipts and explicit exact rollout consent remain missing.
5. Actual protected functional product: NOT demonstrated. Existing dashboard/org/admin/knowledge/intelligence UI and APIs are retained, not replaced with fictional protected-data fallbacks. Public preview remains fictional. Native account/tenant/session/scope and workflow prerequisites remain genuine blockers.
6. BRS integration contract: DELIVERED at `docs/integrations/BRS-CONTROL-CENTRE.md`, with running OpenAPI snapshot. No machine principal or invented endpoint.

## Verification

Details: `docs/demo06-recovery-verification.md`.
Independent review: `/home/black/.hermes/evidence/BRI/DEMO-06R/review-hosted-corrections.md` — bounded PASS, 11 focused tests, zero skips, exit 0. Reviewer repeated the same coverage separately; do not sum overlapping runs.

Integrated affected check: 38 tests, 37 passed and one missing-test-dependency error, no skips. After installing that missing dependency, ONLY the failed operational-extension module was rerun: one passed, no skips, exit 0. It verified actual disposable 45→46→47 apply, exact source pins, original definitions/ACLs, prefix/checksum denial, signed full-ledger binding, onboarding, audit rollback and retirement/replay. The original invocation was not all-green. No broad historical suite, PG17/empty-volume requalification, AM15 or A19.3 qualification was run.

## Owner actions — immediate

Use unchanged `scripts/demo04/owner-appointment.md`:

1. Reauthenticate in Dashboard; verify current accepted Owner membership of the signed-in Management account in the exact project's organization; record organization slug and that account identifier privately.
2. Explicitly authorize exact temporary `bri_am7_platform_executor` setup. Read-only catalog observation found it absent. No general runtime/owner credential substitution.
3. Existing prepared account `ray@blackravenstudios.nl`, UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`: ordinary password/TOTP, fresh native proof through hidden prompt, no token/password/code in chat/logs.
4. Review canonical request and approve its exact displayed hash; Owner permit → dedicated executor operation → ALWAYS reconcile and retire authority. Original 33-row pin is unchanged. Ambiguous execution means reconcile, not retry.
5. After successful appointment/retirement, enable supported normal Supabase backend auth and exercise the real browser native-session/workspace flow. Provider authentication and native platform admission must be reported separately.

Accepted conventional development session-lifecycle limitation is carried forward, not requested again. No waiver of MFA, native authorization or isolation.

## Shared database rollout

Read-only installed ledger: 33 entries, digest `4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133`.
Exact plan: `docs/demo06-rollout-plan.json`, plan digest `2929f265d0098a49f32f8cc27d17e98071a37887e8f06c400e952bcb63327b15`.
Remaining: 0048, 0030–0040, 0049_0, 0049 boundary — 14 files, final 47 rows. 0041 excluded.
Execution/approval checklist: `docs/demo06-rollout-readiness.md`.

No migration executed. First appointment/retirement precedes rollout. Provider full-project recovery readiness remains distinct from BRI-only logical archive coverage. A fresh approved BRI backup and isolated restore are needed to create a real bound rollout packet; no fake receipts were supplied. Runtime role/storage/worker enrollment/enablement needs separate applicable authorization even after schema approval. A15/A18 runtime risk gates remain closed.

## CSV, XLSX and Noordlicht

Isolated qualification: signed CSV/XLSX intake, private originals, worker processing, classification, independent review/validation and SQL caller denials pass; XLSX TCP path works while private socket-only guard is preserved. Shared operational workflows: NOT enabled/exercised, awaiting rollout/runtime/customer permissions. Held XLSX publication stays off. No implicit knowledge grants.

Existing 16-document Noordlicht pack retained: eight CSV/eight XLSX; all file sizes/SHA256s match its manifest. Accepted parser qualification is historical, not rerun. Pack: `demo/noordlicht/manifest.json`; resumable preparation: `docs/demo05-loading.md`.

Intended customer accounts remain `blackravenstudios@outlook.com` and `ray.fluffy@outlook.com`. Distinct accounts suffice; platform account cannot count. No invitation, activation or grant performed. Use existing `scripts/demo04/customer_OPERATOR_README.md` and `docs/demo05-operations.md` for first-recipient/mailbox/password/MFA qualification, exact approved invitations, native two-admin onboarding and activation. Explicit record/version knowledge access is separate. No seeding or Zilvermeer modification.

## Intelligence

Existing three versioned profiles and governed offline preparation are retained: Decision Support, software-request/portfolio assessment, long-term/strategic planning. Protected evidence selection, literal evidence/gaps/citations, readable report and Markdown/JSON exports have prior isolated evidence; they were not demonstrated with the real account here. Governed offline adapter is documented in `docs/demo05-ai.md`; no external AI expenditure or data transfer. Do not equate browser deterministic brief generation with live model analysis. No fictional fallback for protected evidence.

## BRS integration and hosting

Cloudy handover: `docs/integrations/BRS-CONTROL-CENTRE.md`; exact companion contract snapshot: `docs/integrations/BRS-CONTROL-CENTRE.openapi.json`.
Actual blockers: first platform appointment, no reachable hosted HTTPS backend, and no approved M2M principal if unattended privileged integration is required. Public health can be consumed without inventing machine authority. Platform account does not confer customer data access.

Hosting comparison and shortest route: `docs/demo06-hosting-readiness.md`. Existing Railway browser shows login wall; empty vault. Allowance issue cannot be diagnosed without authorized account access. No additional expenditure or deployment. Vercel request-only Python does not qualify existing persistent worker/storage lifecycle; free ephemeral containers are not a full ingestion replacement. Keep working local operation until existing dedicated Railway no-spend capacity and deployment prerequisites are established. n8n untouched.

## Restart (ordinary local development only)

Do not start duplicates on 3103/8000. Frontend, in a dedicated WSL terminal:

    cd /home/black/.local/share/bri-demo-01/web
    export PATH="$HOME/.hermes/tools/node-26.12.1-linux-x64/bin:$PATH"
    export NEXT_TELEMETRY_DISABLED=1
    npm run dev

This resolves BOTH Linux Node and npm using the existing toolchain; do not use the Windows npm shim. Existing ignored frontend env contains only public provider configuration/server API origin, not database/admin secrets.

Backend, from the worktree in another terminal, reproduce the tested restricted in-memory configuration below. It reads the pre-existing original env without modifying that repository, copies only public provider configuration and restricted DATABASE_URL, forces verify-full with the existing public CA, and leaves auth/writes disabled:

    /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -c "import os,sys; from dotenv import dotenv_values; from urllib.parse import urlsplit,urlunsplit; v=dotenv_values('/mnt/c/Users/black/Documents/BRS/BRI/.env.local'); assert v['SUPABASE_URL'].rstrip('/')=='https://bwqdyibvuecgthtatrtv.supabase.co'; u=urlsplit(v['DATABASE_URL']); os.environ.update(SUPABASE_URL=v['SUPABASE_URL'],SUPABASE_PUBLISHABLE_KEY=v['NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY'],DATABASE_URL=urlunsplit(u._replace(query='sslmode=verify-full')),PGSSLROOTCERT='/home/black/.local/share/bri-demo-01/deploy/supabase-root-2021.crt',BRI_ENVIRONMENT='hosted-development',BRI_AUTH_MODE='disabled',BRI_DEV_AUTH_ENABLED='false');sys.path.insert(0,'src'); import uvicorn; uvicorn.run('bri.api.main:app',host='127.0.0.1',port=8000,access_log=False,proxy_headers=False,server_header=False)"

Use a clean operator environment without inherited PG overrides or SSLKEYLOGFILE. Do not replace disabled auth or enable ingestion just to make the walkthrough green. Processes currently run under this agent's background sessions; workstation/session restart may stop them. No system service installed.

## Fifteen-minute demonstration

Available now (honest restricted walkthrough):

- 0–3 min: open real login; show account-provisioned/MFA requirements without entering credentials into chat. State actual admission is pending.
- 3–5 min: inspect backend live/ready and exact shared project/role evidence; distinguish database health from auth.
- 5–9 min: open `/preview`; explicitly label all fictional interface data. Navigate dashboard, organisation, knowledge and administration design; not actual protected functionality.
- 9–12 min: inspect existing Noordlicht pack and report/profile preparation, showing no hosted upload/seed happened.
- 12–15 min: show Cloudy's contract, exact rollout plan and immediate Owner ceremony checklist.

After the authorization/runtime gates clear (NOT currently demonstrated): actual platform login; two customer account onboarding/activation; organization/department context; NL-01 CSV and NL-02 XLSX submission with exact authorized catalogue metadata; processing/status; switch eligible account for independent review/validation; explicit supported knowledge access; authorized search and provenance; profile question/evidence/gaps/report; fresh Markdown/JSON export. Do not promise XLSX publication or a new access-maintenance operation where held/unsupported. Do not squeeze a 120-second security ceremony into a sales-demo timer.

## Usage and remaining blockers

Provider allowance/token consumption is not exposed by the available task tools, so an exact usage percentage cannot be verified. No purchases, allowance resets or model changes. One bounded independent reviewer only; its notification reported 10 API calls. Historical evidence was reused; current tests stayed affected-scope. The requested 20% reserve is a target, not a measured result.

Assignment remains incomplete against the full success definition until actual authenticated protected product use is verified. Next required intervention is Owner Dashboard/binding/temporary-executor consent; do not report the candidate, preview or isolated tests as a completed functional live journey.
