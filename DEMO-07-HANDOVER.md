http://localhost:3103/login — LIVE bootstrap committed; ordinary password/TOTP login is ready for the Owner to attempt.

# Live execution update — 2026-12-06

The approved two-fragment extension is installed. Exact platform bootstrap committed at 2026-12-06T16:25:29.360703Z and was independently verified at 16:25:31.727044Z. Target Auth UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80` / `ray@blackravenstudios.nl` maps to active native principal `be9bf18b-34a9-4e20-8347-e715f4310341`, with the existing platform role. Installation `33dba40f-e4f6-407e-9a2d-b9aa1eb015bd` is consumed; immutable infrastructure audit `a7a98675-49e0-4d6f-8a82-81eb92b56b23` records actual actor postgres. Bootstrap EXECUTE and reader delegation are revoked; old temporary executor remains retired. No target-user authentication/token/session was used to assign the role.

Owner's direct daily-backup/recovery-access attestation and explicit narrow development recovery-risk acceptance were recorded. Continuous PITR, exact retention and comprehensive provider coverage remain unverified. The existing restored BRI-only backup was reused after verifying source, archive/recovery binding and unchanged ledger. Ownership/ACL/role recovery contingency was documented before execution. No reviews or backup rehearsals repeated; no Auth/Storage write, password/MFA change, unrelated migration, customer operation, provider restore, new project, upgrade, deployment or spending.

Independent catalog readback confirms unchanged existing owners/ACLs/RLS/policies/functions, role flags/memberships and historical33-ledger. Private in-memory comparisons confirm unchanged password verifier and factor metadata. The unmodified restricted bri_app connector resolves platform-only management permissions, no customer tenants or knowledge grants. Backend live/ready and frontend login return200; no restart was necessary. Actual browser password/TOTP login and platform dashboard access await Owner confirmation. Milestones2/3 are NOT started. Authentication-abuse production gate remains OPEN and explicitly deferred, not waived or accepted as full M1.

Operational receipt: `/home/black/.hermes/evidence/BRI/DEMO-07/live-bootstrap-result.json`. Full before/after catalogs, phase outputs and receipt: `/home/black/.hermes/evidence/BRI/DEMO-07/live-execution-mc75ewov`. Recovery procedure and attestation are adjacent in the evidence directory. Evidence is not committed with private operational material.

## Historical implementation checkpoint — retained below

The following sections describe the pre-execution checkpoint and its then-pending approval gates. The live update above supersedes those status/approval statements; source/review provenance and remaining unrelated gates remain applicable.

# DEMO-07 Milestone 1 checkpoint — 2026-12-06

## Delivery and disposition

Branch `demo/demo-03`; implementation commit `99405d1876acadf1b69855dd8eb84319de4c7c99`, exact reviewed tree `e6d0c3ef2e76cf16b435e600030b085e3eba8380`. Implementation push read back from `refs/heads/demo/demo-03` at that exact SHA. Prior reviewed retirement correction preserved in `86c0c9ebdef94a3ffa5739b73e3b81b1199c703f`. No main/force push or original working-tree branch change. `web/AGENTS.md` remains pre-existing untracked framework output, not discarded or included.

Changed bootstrap/admission boundaries: independently reviewed technical PASS. Full Milestone 1: INCOMPLETE/HOLD, specifically server-side progressive failed-login cooldown/direct-provider enforcement. Real browser password/TOTP admission remains unqualified pending live approval. This checkpoint does not close the production gate or claim customer GUIs are delivered.

## Implemented and reused

- Retired/suspended DEMO-06, preserving implementation/history/evidence. At 2026-12-06T09:55:03.882086Z the executor readback was NOLOGIN, password NULL, no schema/command privileges; permit/appointment consumption/platform/link/BRI-session/executor-session counts all zero. Temporary credential copies absent. Runnable old path is a refusal-only stub; previous source retained as `run.sh.SUSPENDED-DEMO07`.
- Private infrastructure-owner bootstrap resolving the exact provider UUID through provider-owned Auth state, creating/reconciling native identity and assigning the existing platform role without target authentication, token extraction, target consent hash, temporary executor or credential rotation.
- Native grant, actual infrastructure-actor immutable audit, one-use consumption and bootstrap EXECUTE retirement are transactional. Independent readback and exact provider-reader delegation retirement follow. Duplicate, concurrent or conflicting state denies; ambiguous outcomes stop without retries.
- Reuse existing roles, RLS, tenant separation, native identity and session machinery. No implicit customer membership/knowledge access. Supabase password/TOTP authentication remains normal. New guard rejects a mapped identity with no platform role or tenant membership before BRI session creation.
- Updated native-access guidance and safe provider 429 wait feedback. Feedback is NOT server-side rate limiting.

ADR: `docs/decisions/DEMO-07-01-identity-access.md`. Supported procedure and exact checksums: `docs/demo07-bootstrap.md`. Operator: `scripts/demo07/bootstrap.py`. Two SQL fragments: `db/iam_changes/`. Existing 33-row ledger unchanged; independently tracked extension package digest is stored with the installation. New source does not enter generic historical migration discovery.

## Verification

Frozen export `/home/black/.hermes/cache/scratch/demo07-m1-review-tfbgs2tg/export`; archive SHA256 `5af4e051b72f5255f3d94ae9c4939bc1f5b0d5746aa75fb63c1d7638bfe6fe23`.

Parent frozen acceptance: 59 focused Python tests and 11 JS tests, both exit 0, no failures or skips. This covers new bootstrap/operator tests plus adjacent authentication/workspace API contracts, not a full historical suite.

Independent review: `/home/black/.hermes/evidence/BRI/DEMO-07/review-bootstrap.md`. Reviewer independently ran 10 focused Python and 11 JS tests, exit 0/no skips, and additional isolated RLS/ACL/immutable audit/retirement probes. These overlap parent coverage and must not be summed as unique tests. Exact ten-path source delta and exported content verified. No material defect found in changed boundaries; full M1 remains HOLD for unimplemented abuse prevention.

Qualification is isolated PostgreSQL with real restricted roles and signed fictional provider responses. It is not a real provider password exchange, actual recipient onboarding or real authenticated browser session. Initial failed diagnostic runs and corrections are retained in the procedure/session evidence; they are not counted as green acceptance.

## Running application

- Existing Next dev process `proc_486b0693d108`, loopback 3103.
- Restarted backend on new source, `proc_8ce96b1da258`, loopback 8000, `deploy.backend:app`, Supabase authentication, access/proxy/server-header logging disabled. Fresh exec environment passes only application configuration/public provider key/restricted bri_app DSN and certificate, not infrastructure DSNs or provider administrative keys.
- Actual HTTP: /live 200; /ready 200 database=ok; unauthenticated /v1/me/workspace 401; frontend login 200 with updated assign-or-restore guidance rendered.
- Shared operational database remains project bwqdyibvuecgthtatrtv. No substitute operational database or new project. No live bootstrap schema/identity/role operation, migration, invitation, activation, knowledge grant, deployment, expenditure, password change or MFA change occurred. Only specifically authorized retirement cleared the old temporary executor password.

## Required Owner actions / approval gate

Review and explicitly approve the infrastructure trust-root change (actual authorized project postgres capability; not machine-attested Supabase organisation ownership), the exact two-file extension package, and one initial bootstrap for Auth UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`, expected email `ray@blackravenstudios.nl`, project `bwqdyibvuecgthtatrtv`, organisation `gcqyotxtrpfnghvsdagi`, development only.

Package SHA256: `3660b2219465175453375b2f1a283609392bf30fe85d879a220666a3653e4a7a`.

After separate approval the agent can execute read-only inspection, installation, exact one-use assignment and retirement using existing private infrastructure configuration. Owner does not extract tokens, enter a target-session ceremony or use a database console. Only after confirmed native receipt, use ordinary fresh email/password/TOTP login at the URL above. No target password/MFA change is needed. A bootstrap approval is not full M1 acceptance or production clearance.

Separately, verify current Supabase plan/Rate Limits/Auth Hook entitlement read-only and decide a no-spend direct-provider enforcement path plus anti-lockout/source policy. Account/source versus global account lockout and hook outcome persistence require qualification. No provider plan upgrade or compensating browser-only limiter is authorized/implemented. Existing authentication-abuse production gate remains OPEN; safe error messages do not close it.

## Remaining milestones and integration

Milestones 2/3 platform/customer IAM GUIs, preactivation role assignment/onboarding and full account lifecycle remain pending successful live platform login and focused implementation. Existing staged provisioning/lifecycle/administration routes remain held, not enabled by this checkpoint. Floor-two customer-admin eligibility, account-level separation, explicit scoped knowledge grants and other production gates remain unchanged.

BRS Control Centre contract remains `docs/integrations/BRS-CONTROL-CENTRE.md`. No public bootstrap endpoint or machine identity was introduced. Existing public route versions/shapes remain; session start now explicitly denies otherwise valid mapped-but-unassigned identities. Cloudy's machine-to-machine identity decision is still separate from infrastructure bootstrap. No AM15/A19.3 work resumed.
