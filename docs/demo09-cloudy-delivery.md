# DEMO-09 deployment and final governance (Cloudy) — 10 December 2026

Branch `cloudy/bri-demo09-delivery`, continuing from `2e27ddf`. Live change so far: H0 on the Vercel project `bri` (protection All Deployments, root `web`, Node 22.x). Nothing pushed or deployed.

## 1. Administrator suspension governance — implemented (`db/iam_changes/0008`)

Separate, idempotent extension after 0007; the accepted IAM manifest is untouched.

- **Suspension is never blocked by the administrator minimum.** The 0009 count-based loss triggers are removed; the governance fence stays.
- **Immediate suspension** (`POST /v1/customers/{customer}/administrators/{principal}/suspension`): by any active customer administrator of that customer (fresh TOTP, live session; eligibility not required) or by the platform customer-administration authority. No Supabase step. The account and membership are suspended, its sessions are revoked by the existing security triggers, its authority and eligibility end, and the action is audited (`tenant.client_admin.suspended` / `platform.client_admin.suspended`).
- **States:** 2 eligible = normal, 1 = degraded, 0 = recovery required (returned by the suspension call).
- **Ordinary work continues** in every state: `client_is_operational` and the same inline gate in provisioning, CSV/XLSX intake, knowledge search scopes and the classification catalogue now mean "activated". Only activation and raising the minimum still require two eligible administrators.
- **Four-eyes stays blocked below two:** requester and reviewer must be distinct eligible administrators (unchanged 0010 checks); 4-hour freshness preserved.
- **Recovery** (`POST /v1/platform/customers/{customer}/recovery-administrators`): platform authority only, only for an activated customer whose non-suspended administrator accounts are below the minimum, only up to the minimum, mailbox-bound identity, never the platform actor itself. The replacement confirms with its own password + TOTP through the existing confirmation. Audited (`platform.client_admin.recovery_prepared`). The platform authority holds only `platform:client_admin:manage`, never knowledge access.
- A customer administrator account can never receive a platform grant (kept invariant).
- **Qualification:** 60 checks (DB + real HTTP).
- **Later migrations cannot bring the old rule back:** the ingestion rollout now applies the checksum-pinned 0008 gate patch inside every migration transaction, before the ledger row and COMMIT; an unrecognised administrator-count gate makes that migration fail. Tested on 0030–0040 (unprotected path reintroduces the rule; rollout path leaves none; a new unrecognised gate cannot commit).
- **Independent review:** no blockers. Fixed: recovery now counts standing (non-suspended) administrators, not eligible ones; platform-grant separation restored. Documented, not changed:
  - one platform administrator can suspend all customer administrators and prepare replacements alone (your earlier decision that one BRS platform admin may create, activate and prepare). Replacements still get no roles or knowledge access until customer-side role assignment.
  - a suspended administrator is not reinstated; the replacement is a new account.
  - no web form yet for suspension/recovery; the API workflow is complete.

## 2. Binding PG17 qualification — WSL commands

Save the attached `cloudy-demo09-hosted.bundle` to your Windows Downloads folder. Then, in WSL:

```bash
REPO=/mnt/c/Users/black/Documents/BRS/BRI
BUNDLE=/mnt/c/Users/black/Downloads/cloudy-demo09-hosted.bundle
sha256sum "$BUNDLE"    # compare with the value in the chat message
EXPECTED=<revision from the chat message>
cd "$REPO"
git bundle verify "$BUNDLE"
# Import into a separate remote-tracking ref: no local branch, worktree or stash is touched.
git fetch "$BUNDLE" "refs/heads/cloudy/bri-demo09-delivery:refs/remotes/cloudy/bri-demo09-delivery"
test "$(git rev-parse refs/remotes/cloudy/bri-demo09-delivery)" = "$EXPECTED" && echo "revision OK"
WT="$HOME/.local/share/bri-demo08/demo09-cloudy-hosted"
git worktree add --detach "$WT" "$EXPECTED"
cd "$WT" && git status --short    # must print nothing
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
PYTHON=.venv/bin/python scripts/demo09/owner_qualification.sh \
  "$HOME/.local/state/bri-demo09-recovery-20261210T111618Z"
```

The script reuses the existing recovery receipt (read-only check), runs Hermes's PG17 AM7 replay, then PG17 + exact AM7 + 0005/0006/0007/**0008** with all 60 checks and the ingestion-order check, then the pool on PG17. Send me the output.

## 3. Hosting — prepared, first action ready

See `deploy/BRI-BRSTUDIOS-DEPLOYMENT.md` (verified facts, protection per surface, exact callbacks, H0–H6).

Implemented for hosting:
- **API edge gate**: the Railway API answers only the BRI web server (shared secret header); `/live` and `/ready` stay open for the health check. Fails closed at startup without the secret. Tested, including the held-ingestion assembly.
- **Docker build fix**: the API image could not have built (excluded file copied); fixed and checked against the build context.
- Region pinned to Dublin (`dub1`), next to Supabase eu-west-1.

Pre-deployment checks done: costs (Vercel no charges so far; Railway ≈ $5–8/month), access protection per surface (Vercel All Deployments is free on all plans; Hobby allows one external tester), Supabase invitations work with signup off (Supabase Auth source), CAPTCHA coverage, restricted `bri_app` runtime credential, exact origins and callback (`https://bri.brstudios.nl/auth/callback**` only), and all unfinished features unset.

## 4. Remaining work

Tests: Python 1,055 (only the known environment-specific CLI test fails), web 363 passed / 0 failed, typecheck clean. AI adapter, Knowledge Base mapping and pooling unchanged and still disabled.
