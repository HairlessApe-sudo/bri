# DEMO-09 hosted development execution (Cloudy) — 10 December 2026

Branch `cloudy/bri-demo09-delivery`. It continues from `5308a65` and descends linearly from Hermes's `4606b9e`. **No live system was changed. Nothing was pushed or deployed.**

## Delivered since the morning report

| Commit | Content |
|---|---|
| `fbf51d8` | Owner governance decision. `db/iam_changes/0007_administrator_governance.sql`: persistent administrator eligibility, 4-hour four-eyes freshness |
| `8e5e53b` | Independent-review fixes. Owner procedure `scripts/demo09/owner_qualification.sh` and the PG17 binding mode |
| `026061d` | Executable hosting package `deploy/BRI-BRSTUDIOS-DEPLOYMENT.md` (H1–H8); `web/vercel.json` pinned to `dub1` |
| `d47c45b` | External AI adapter behind the Gateway + Privacy Shield (prepared, not executable). Proposed NL-03/13/15 catalogue mapping |

### Governance (0007, separate extension after 0006; accepted manifest `b7dd8389…` untouched)

**Persistent eligibility.**
- A customer administrator counts as eligible once they have confirmed their own access with a password + TOTP sign-in. Eligibility no longer lapses after 15 minutes.
- **Activation no longer needs both administrators to sign in at the same time.** The harness activates with 3-hour-old evidence and stays operational with 30-day-old evidence.

**Eligibility still ends immediately on any of these:**
- provider factor removal;
- a provider credential change after the evidence (password, authenticator, recovery codes);
- an unconfirmed credential operation;
- suspension, deactivation, deletion request or identity-link loss.

After a credential change, only a newer-TOTP re-confirmation restores eligibility (tested).

**Four-eyes.**
- Two distinct eligible accounts; both may belong to the same person.
- 4-hour authentication freshness, enforced in SQL (`approval_actor`, patched in place), the route step-up and the approval context.
- 3 h 50 min is accepted; 4 h 10 min is denied.
- Every other step-up keeps 15 minutes.

**Unchanged:** mandatory aal2/TOTP, current authorization, tenant isolation, RLS, session revocation and auditing.

**Qualification.**

| Check set | Result |
|---|---|
| Lifecycle | **43 checks** (DB + real HTTP endpoints) |
| Pool | 8 checks |
| Python | 1,050 tests; the only failure is the known environment-specific `test_demo05_operations` CLI test |
| Web | 361 passed, 0 failed; typecheck clean |

**Independent review.**
- Two blockers and two should-fix items were found, all fixed and re-verified:
  - the four-eyes window was not applied in the approval context;
  - a password change and a pending credential operation did not end eligibility.
- No blockers remain.

### Binding qualification (PG17 + exact AM7) — one command for the Owner

WSL is not reachable from here, so this runs on your machine:

```bash
cd ~/<repo with this branch> && scripts/demo09/owner_qualification.sh
# optional argument: evidence dir (default ~/.local/state/bri-demo09-recovery-20261210T111618Z)
```

The script has four steps. All are local and use disposable clusters: no DSN, no network, no hosted access.

1. **Recovery evidence, read-only.** Checks file privacy, the application-only archive scope, the archive checksum recomputed against both `backup.json` and `recovery.json`, the isolated restore, the project ref, and both ledgers against the **33-entry** accepted baseline. The rehearsal is not repeated.
2. Hermes's PG17 AM7 + accepted IAM manifest replay.
3. PG17 with the exact AM7 artifacts (`~/.local/share/bri-dev-02-am15`), no shims, then 0005 → 0006 → readback → 0007 → readback, then all 43 lifecycle/governance checks.
4. The pooled runtime on the same PG17 replay.

Send me the output. A PASS closes the binding qualification for 0005–0007.

### Hosting

`deploy/BRI-BRSTUDIOS-DEPLOYMENT.md` is the execution package (H1–H8). It covers:
- the exact action per step, with check and rollback;
- environment variables per host;
- region (Dublin / EU West, next to Supabase eu-west-1);
- costs (≈ $5–15/month, Railway only);
- readiness criteria.

Key points:
- **Existing Vercel project `bri`, Production designation, CLI deploy of the exact commit. No push.** Pushing triggers Preview builds.
- **Tester restriction:** Vercel Authentication with scope "All Deployments", which covers the production custom domain. Vercel announced this is now free on every plan. The previous $150/month add-on no longer applies; confirm there is no charge prompt in the dashboard.
- On top of that: the BRI application gate (provisioned principal + TOTP). H5 also turns Supabase signup off (it is currently **on**) and enables CAPTCHA and the rate limit.
- Unqualified features stay unset or held: lifecycle, preparation, ingestion worker, governed workflows, AI.

### AI provider (prepared, not executable)

`src/bri/intelligence/providers.py` contains an OpenAI-compatible adapter, so it works with the Vercel AI Gateway or a direct provider.

**Execution gate.** It needs both:
- an `EgressApproval` (approval reference, exact HTTPS host, model, processing region) at composition; and
- `BRI_AI_EXTERNAL_EXECUTION` equal to that reference at every call.

No route composes the adapter.

**Path to the provider.** It is reachable only through the existing Gateway (`AnalysisService`), which enforces:
- fresh evidence authorization;
- Privacy Shield attestation (masked or blocked content never leaves);
- cost and size bounds;
- the strict excerpt-only output contract (invented text is rejected).

**Labelling.** Provenance labels results `external-model` vs `deterministic`, so deterministic briefs are never presented as AI.

**Hardening after independent review** (no blockers found):
- the adapter is immutable and re-checks its endpoint at every call;
- it accepts calls only from the Gateway (capability);
- IP-literal hosts are refused;
- responses must be uncompressed, with an overall deadline and a raw-size bound;
- provenance records `egress: attempted / refused_before_send / completed`, so a failed call that may have delivered content is visible.

**Tests** use mock transport only; no external AI was called.

### Knowledge Base

`demo/noordlicht/classification-mapping.proposed.json`:
- adds 2 categories and 3 classifications;
- maps NL-03 → `process.intake` (+ `process.continuity`), NL-13 → `lessons.channel`, NL-15 → `process.continuity`;
- is bound to the exact file hashes and validated against the 0037 catalogue constraints.

It is **proposed** and applies only through the catalogue operator path as part of K2.

## Owner decision needed (governance, from review)

**Problem.** With persistent eligibility, the existing guard `guard_client_admin_loss` (0009) refuses to suspend, unlink or revoke an eligible administrator when that would leave fewer than two eligible. Before, this rarely triggered because eligibility lapsed after 15 minutes.

**What works today.**
- Removing the person's authenticator (or resetting their password) at Supabase ends eligibility at once; after that, suspension is allowed (tested).
- Confirming a third administrator first also works.

**Options:**
1. Accept this: the documented emergency path is "remove the authenticator at Supabase, then suspend".
2. I add a governed platform override that may drop below the minimum. The customer becomes non-operational and the override is audited.

My recommendation is 1 for the demo.

## Ordered approval queue (act top to bottom; each item independent)

| # | Approval | What happens | Prerequisite |
|---|---|---|---|
| 1 | **Run `scripts/demo09/owner_qualification.sh`** | Local binding qualification; send the output | — |
| 2 | Governance option 1 or 2 (above) | Decision only | — |
| 3 | H1 Railway service `bri-api` (EU West) | CLI `railway up` of the exact commit; set variables; `/live` and `/ready` | — |
| 4 | H2 Vercel project settings | Root `web`, Node 22.x, Vercel Authentication **All Deployments**, Production env vars | — |
| 5 | H3 Vercel Production deployment | `vercel deploy --prod --skip-domain` → checks → `vercel promote` | 3, 4 |
| 6 | H4 Domain + DNS | `bri.brstudios.nl` on project `bri`; `bri` and `api.bri` CNAMEs at rzone.de | 5 |
| 7 | H5 Supabase Auth | Redirect URL, **signup off**, CAPTCHA + rate limit, then the Turnstile key on Vercel and a redeploy | 6 |
| 8 | H8 Spend limits | Railway hard usage limit; Vercel spend management | 3 |
| 9 | A — create login `bri_customer_admin_api` | NOLOGIN→LOGIN, NOINHERIT; password via private prompt | 1 |
| 10 | B — install accepted manifest `b7dd8389…` | Hermes's installer, unchanged | 9 |
| 11 | B2 — apply 0005, 0006, readback, 0007, readback | Separate extensions | 10 + item 1 PASS |
| 12 | Q3 — runtime enablement | Railway: `BRI_CUSTOMER_ADMIN_DATABASE_URL`, `BRI_CUSTOMER_LIFECYCLE=qualified`. Vercel: `BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` | 11 |
| 13 | Q4 — `BRI_DB_POOL=qualified` on Railway | Pool (qualified locally) | 3 + item 1 PASS |
| 14 | O1 — confirm the account roster | Noordlicht: `blackravenstudios@outlook.com`, `ray.fluffy@outlook.com`? BRS: which two? | — |
| 15 | O2–O5 — onboarding | Create the BRS customer; invite the roster; prepare; each confirms once; activate (no simultaneous sign-in needed) | 12, 14 |
| 16 | H6 — tester access | Vercel project access for the named testers | 4 |
| 17 | K1 — 14-file ingestion schema rollout | `docs/demo06-rollout-readiness.md` steps 1–7 | backup |
| 18 | K2 — catalogue mapping (proposed file), NL load, review, publication, grants | Operator path | 17 + 15 |
| 19 | G — push branch | Triggers a Vercel Preview build (protected) | optional |
| 20 | AI — external provider | Choose provider/host/model/region; issue an approval reference; add a Shield policy for `ai_provider`; set a cost cap | separate |

**Critical path to a tester-ready hosted demo:** 1 → 3, 4 → 5 → 6 → 7 → 16. The platform journey works after that. Customer onboarding adds 9–15.
