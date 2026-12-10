# Cloudy overnight delivery — morning report (10 December 2026)

## Executive summary

On top of Hermes's DEMO-09 integration candidate, without touching any live system:

- Customer administration is wired to the one delivered IAM operation (initial administrator preparation), held behind a flag.
- The Knowledge Base and Decision Support journeys are coherent and show their evidence status in plain language.
- Three evidence-based fixes address the slow page loads.
- The hosted package for bri.brstudios.nl is actionable.

Nothing was deployed, pushed, migrated, provisioned or activated.

## Product functionality

| Area | Implemented | Tested | Integrated | Awaiting live approval | Blocked |
|---|---|---|---|---|---|
| Customers: listing, details, eligibility, activation readiness | Yes | Unit and render tests | Live platform status contract (`/v1/me/workspaces`) | — | Full directory, creation and activation: no backend operation exists |
| Initial administrator preparation | Form with confirmation, loading state, server-confirmed result and refresh; dedicated same-origin route | 6 client and route tests; generic proxy still refuses the path | Hermes's `POST /v1/platform/customers/{tenant_id}/initial-administrators` | Installing `bri_customer_admin_api`, `BRI_CUSTOMER_ADMIN_DATABASE_URL`, `BRI_UI_CUSTOMER_ADMIN_PREPARATION=qualified` | Needs both customer Auth accounts to exist first (user IDs) |
| Knowledge Base | Search errors and loading stay inside the results panel; status meaning; literal-passage label; term highlighting; scope names; record filter; empty states; evidence trail and copy citation; export | Helper and view tests; fixture browser journey at 1360 and 390 px | Existing protected read contracts | Live corpus, publication and grants | Submission, classification and review remain unavailable (held) |
| Decision Support | Deterministic summary, findings, coverage table with gaps, risks and limitations, explicit "no recommendation" checklist, exports; AI panel marked unavailable | Brief and parallel fail-closed tests; fixture browser journey including Markdown export | Existing profiles and protected reads | Live evidence | External AI not authorized; no provider connected |
| Performance | API database work off the event loop; reused Auth TLS client; duplicate MFA lookup skipped for verified `aal2`/TOTP sessions; briefs run 4 sequential stages instead of ~14 sequential calls; `[BRI_API_TIMING]` | Python and JS tests | — | Owner measurement with a real session | — |
| Deployment | `deploy/BRI-BRSTUDIOS-DEPLOYMENT.md` | Production build passes | — | Approvals A1–A6 | — |

## Technical evidence

- **Start:** `demo/demo09-cloudy-integration` @ `aa092e4`. Copied read-only from the Owner's BRI repository (shared `.git`) via a bundle written to `.git/cloudy-overnight-import.bundle`, the only file I created there. The working tree, the untracked A19.3 files, worktrees and the stash were untouched.
- **Branch:** `cloudy/bri-overnight-delivery`, 7 commits on `aa092e4` (including the reconciled `b57bc1f`). Delivered as a git bundle; not pushed (this session has read-only GitHub access, and pushing may trigger an auto-deploy).
- **Web tests:** 357 run: 353 passed, 0 failed, 4 skipped (loopback-port and real-runtime fixtures). Typecheck clean. Production build passes.
- **Python:** 1,026 run: 655 passed, 370 skipped (PostgreSQL and live-provider tests), 1 failed. The failure is `test_demo05_operations.CLITests.test_plan_cli…`, which stops at its private operational check (probably because this sandbox runs as root). I fixed the order-dependent request-log failure: operator CLIs call `logging.disable(sys.maxsize)` in-process. I also fixed Hermes's navigation test stub, which was missing `console.warn`.
- **Performance, measured in code (not timed live):**
  - Each workspace request opens 3–4 new TLS database connections, one after another, plus a new HTTPS handshake to Supabase Auth.
  - Those synchronous connections ran on the async event loop, blocking every concurrent request on the worker.
  - Each page load made an extra Auth `/user` call through `listFactors`, duplicating the backend's live factor check.
  - Each Decision Support brief made up to ~14 sequential protected calls.
- **Performance, hypotheses to verify with the timing logs:**
  - The 7,984 ms comes from event-loop queueing plus per-call TLS connections from WSL to eu-west-1.
  - Database connection pooling would be the next large gain. Not attempted: pooling changes session-state semantics and needs review.
- **Fixture preview:** `scripts/overnight/ui_fixture_api.py` serves the fictional Noordlicht CSV pack through the real `answer_question`. It is **not** authenticated acceptance and not authorization evidence.
- **Known limitations:** platform Customers screens and the preparation form were checked by unit and render tests only, not in an authenticated browser. Exact scope is still a client-side display filter. Briefs are limited to 5 citations.

## Owner acceptance (about 15 minutes)

Keep the accepted runtime running as today. To try this branch, run it as a separate candidate with Hermes's `scripts/demo08/local_runtime.py` (`check`, then `backend` and `frontend`) from this branch's source. Don't replace the accepted runtime until it passes.

1. Sign in with password and TOTP at `http://localhost:3103`. Note how long Overview takes to appear, then refresh 3 times.
2. In the backend terminal, read the `[BRI_API_TIMING]` lines; in the frontend terminal, read the `[BRI_WORKSPACE_TIMING]` lines. Copy the numbers only.
3. Open Platform Administration → Customers. Noordlicht shows its tenant, activation and eligibility. Open Details. The preparation form says "Held in this environment" and Review is disabled. Activation shows its checklist and no control.
4. Open My Account, return to Overview, sign out, then sign in again.
5. Optional fixture check, no credentials:
   - Run `PYTHONPATH=src .venv/bin/python scripts/overnight/ui_fixture_api.py`.
   - In `web/`, run `BRI_UI_AUTH_MODE=synthetic BRI_UI_DEV_IDENTITY=user-noordlicht-workspace-reader npx next dev -H 127.0.0.1 -p 3110`.
   - Open `http://127.0.0.1:3110/knowledge`: search "duplicate reference receipt", open a record, then its source.
   - Open `/intelligence`: choose Dienstverleningsbeleid, compose a brief and export it as Markdown.
   - Shrink the window to phone width.

Report the step that fails, never credentials.

## Approval queue

- **A1 — Railway API service:** create one service in EU West from the reviewed commit, auto-deploy off, variables as in the deployment document. Cost ≈ $5–15/month, mostly within the included credit.
- **A2 — Vercel project:** Root `web`, region `dub1`, variables as documented, Preview first, then promote. ≈ $0.
- **A3 — Customer IAM installation (Hermes):** install `db/iam_changes/0003–0004` and the `bri_customer_admin_api` login after independent review. Then set `BRI_CUSTOMER_ADMIN_DATABASE_URL` (Railway) and `BRI_UI_CUSTOMER_ADMIN_PREPARATION=qualified` (Vercel/local).
- **A4 — Accounts:** invite the two intended Noordlicht administrator mailboxes listed in Hermes's DEMO-08 handover. Then prepare both through Customers → Noordlicht using their Auth user IDs, have each complete password and TOTP, and approve activation separately.
- **A5 — Supabase redirect URL:** add `https://bri.brstudios.nl/**`.
- **A6 — DNS:** `bri` CNAME to Vercel and `api.bri` CNAME to Railway on brstudios.nl.
- **A7 — Corpus:** NL-03, NL-13 and NL-15 CSV, with catalogue mapping, separate reviewer, publication, and record and source-version grants (Hermes item 6).
- **A8 — Branch:** review, then push `cloudy/bri-overnight-delivery` without auto-deploy, or merge into Hermes's integration branch.

## Shortest remaining route to bri.brstudios.nl

Approve A3 and A4: that is the critical path, because without customer accounts there is no customer journey. In parallel, approve A1 and A2 for the platform journey, which is demonstrable as soon as they're done. Then A5, A6 and A7, and finally one Owner acceptance pass on the hosted URL. The frontend and backend code for these steps is ready on this branch except the customer creation, activation and directory operations, which don't exist yet.
