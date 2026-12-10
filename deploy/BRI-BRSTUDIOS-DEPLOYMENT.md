# BRI hosted development — https://bri.brstudios.nl

Status: **ready to execute, not executed.** Nothing has been pushed, configured, deployed or purchased. Every numbered step is one Owner approval (H1–H8). Each step lists its exact action, check and rollback.

Hosted development and demonstration environment, restricted to authorized testers. **Not** commercial production. Vercel's "Production" designation is used only so that the custom domain can serve it.

Revision: the tip of `cloudy/bri-demo09-delivery`. The delivery report and bundle name the exact commit. Deploy that commit and nothing else.

## Verified state (read-only, 10 Dec 2026)

**Vercel**
- Team `hairlessape-sudos-projects` (`team_0nhVTaNTKKkpnMmo55MzxbuO`). Existing project **`bri`** (`prj_7TWoqehuRy95JUe8TL22g9o9RBmf`):
  - Next.js, Node **26.x**; `live:false`, no production deployment.
  - Domains: only `*.vercel.app`. **No environment variables.**
  - Vercel Authentication enabled with scope `all_except_custom_domains`; password protection and Trusted IPs off.
- The project is Git-linked to `HairlessApe-sudo/bri`, and every push builds a Preview. **Do not push to deploy.** Steps below deploy with the CLI from a local checkout of the exact commit.
- Domains in the team: `brstudios.nl`, `blackravenstudios.nl`, `brintelligence.nl`. `brstudios.nl` DNS is served by the registrar (**rzone.de** nameservers), not Vercel. The other projects (brs-control-centre, nod, socialadvies-ai, black-raven-saas, brintelligence) are not touched.

**Supabase**
- Project `bwqdyibvuecgthtatrtv` (eu-west-1).
- Recovery rehearsal **passed** (provider backup 10 Dec 02:44; private bri-only archive; isolated restore). Verify the evidence locally with `scripts/demo09/owner_qualification.sh` step 1.
- **Auth `disable_signup=false`** (docs/demo06-authentication-blocker.md): anyone can create a provider account through the public Auth API. That account has no BRI principal and therefore no BRI access, but it should be closed (H5).

**Railway**
- No access from this session. Commands are given for the Railway CLI.

## Architecture

| Layer | Provider | Config |
|---|---|---|
| Frontend | Vercel project `bri` | Root Directory **`web`**, `web/vercel.json` (regions `dub1`), Node **22.x** |
| API | Railway service `bri-api` (EU West) | `railway.json` + `Dockerfile`; healthcheck `/ready` |
| DB + Auth | Supabase `bwqdyibvuecgthtatrtv` (existing) | `bri_app` pooler DSN for runtime; no new database |

The request path is:

Browser → `https://bri.brstudios.nl` (Vercel, Dublin) → server-side `/api/*` route handlers → `https://api.bri.brstudios.nl` (Railway, EU West) → Supabase as `bri_app` under RLS.

Sign-in goes from the browser straight to Supabase Auth, which enforces TOTP/aal2.

## Access restriction (authorized testers only)

Two layers, both required while authentication-abuse protection remains unqualified:

1. **Network gate: Vercel Authentication, scope "All Deployments", on project `bri`.**
   - This covers the production custom domain as well.
   - Vercel announced that this is free on every plan (it previously required the $150/month Advanced Deployment Protection add-on).
   - Only Vercel users with access to the project can open any page, so each tester needs a Vercel account with access (team member, or an approved access request).
   - Confirm in Settings → Deployment Protection that "All Deployments" is selectable on your plan without a charge prompt. **If it shows a charge, stop and decide.**
2. **Application gate (already enforced):**
   - only provisioned BRI principals, with password + TOTP (aal2);
   - tenant authorization and RLS;
   - no public signup UI.
   - **H5 adds:** Supabase "Allow new users to sign up" off. Invitations through the admin API keep working.
   - **H5 also adds:** Turnstile CAPTCHA and a lower per-IP sign-in limit (10 per 5 minutes).

## Environment

**Vercel — Production scope only.** Leave Preview empty, so Previews built from pushes stay inert.

| Variable | Value |
|---|---|
| `BRI_UI_AUTH_MODE` | `supabase` |
| `BRI_API_ORIGIN` | `https://api.bri.brstudios.nl` (or the `*.up.railway.app` origin until DNS exists) |
| `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://bwqdyibvuecgthtatrtv.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | existing publishable key (never secret/service-role) |
| `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` | only together with Supabase CAPTCHA (H5) |
| `BRI_UI_CUSTOMER_ADMIN_PREPARATION`, `BRI_UI_CUSTOMER_LIFECYCLE` | **unset** until Q3 runtime enablement |
| `BRI_UI_GOVERNED_WORKFLOWS`, `BRI_UI_DEV_IDENTITY`, `BRI_CUSTOMER_INVITE_SETUP` | **must not be set** |

**Railway (`bri-api`)**

| Variable | Value | Secret |
|---|---|---|
| `BRI_ENVIRONMENT` | `hosted-development` | no |
| `BRI_AUTH_MODE` | `supabase` (overrides the Dockerfile's `disabled`) | no |
| `BRI_DEV_AUTH_ENABLED` | `false` | no |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | as above | no |
| `DATABASE_URL` | existing `bri_app` pooler DSN, `sslmode=verify-full` | **yes** |
| `BRI_DB_POOL` | `qualified` after Q4 (unset at first deploy); `BRI_DB_POOL_MAX=8`, `BRI_DB_POOL_TIMEOUT_SECONDS=5` | no |
| `BRI_CUSTOMER_LIFECYCLE`, `BRI_CUSTOMER_ADMIN_DATABASE_URL` | **unset** until Q3 | DSN yes |
| `BRI_DEMO05_*`, AI provider keys | **unset** (ingestion worker and external AI held) | — |

Never place these on any host: owner, `postgres` or `bri_migrator` DSNs; service-role or secret keys; bootstrap credentials.

## Execution sequence

| # | Approval | Action (exact) | Check | Rollback |
|---|---|---|---|---|
| H1 | Railway service | Workspace and project of your choice, region **EU West**, no Git auto-deploy. From a clean checkout of the commit: `railway link` → `railway up --service bri-api --detach`. Set the variables above in the dashboard. | `curl -s https://<svc>.up.railway.app/live` returns `{"status":"ok"}`; `/ready` returns `{"status":"ready","database":"ok"}` | `railway down` or scale to 0; delete the service |
| H2 | Vercel project settings | Project `bri`: Root Directory `web`; Node **22.x**; Deployment Protection → Vercel Authentication → **All Deployments**; add the Production env vars. | Settings readback; the `*.vercel.app` URL demands Vercel login in a private window | Restore the previous scope `all_except_custom_domains`; delete env vars |
| H3 | Vercel Production deployment | From the clean checkout: `cd web && vercel link --project bri && vercel deploy --prod --skip-domain`. Check the deployment, then `vercel promote <url>`. | `vercel curl /login --deployment <url>` → 200; `/api/bri/v1/me/tenants` without a session → 401; lifecycle routes → 404 `held` | `vercel rollback` / remove the promotion; no other project affected |
| H4 | Domain + DNS | `vercel domains add bri.brstudios.nl bri`. At **rzone.de**: `bri` CNAME → the target Vercel shows (TTL 300). For the API: Railway custom domain `api.bri.brstudios.nl` → `api.bri` CNAME → the Railway target. Nothing else in the zone changes. | `vercel domains verify bri.brstudios.nl`; HTTPS certificate issued; Vercel login wall shown on `https://bri.brstudios.nl` | Delete both records; remove the domain from the project |
| H5 | Supabase Auth | URL configuration: add `https://bri.brstudios.nl/**` to redirect URLs (keep localhost). Turn signups off. Enable CAPTCHA (Turnstile) and lower the sign-in rate limit; then set `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` and redeploy (H3 command). | Invite and recovery links land on `bri.brstudios.nl`; a sign-in without a CAPTCHA token is refused by Supabase | Remove the URL; restore the previous Auth settings |
| H6 | Tester access | Grant the named testers access to the Vercel project. Provision only the confirmed account roster in BRI (O-steps below). | Each tester reaches the BRI login, then needs password + TOTP | Remove Vercel access; suspend the principal |
| H7 | Monitoring | Railway logs `[BRI_API_TIMING]`; Supabase Auth logs; provider security-event ingest (see note). | Weekly check during the demo period | — |
| H8 | Spend limit | Set Railway usage limit (e.g. $20/month hard) and Vercel spend management on the team. | Dashboard readback | — |

**Provider-event note (0007).**
- Administrator eligibility is persistent. It now ends through provider security events (factor removal, password change), suspension or link removal.
- If the webhook or event ingest stops, eligibility is not withdrawn.
- During the demo, check weekly that provider events are arriving. If in doubt, suspend the account: the four-eyes guard allows that once the authenticator has been removed at Supabase.

## Cost (forecast — confirm in dashboards)

| Item | Estimate |
|---|---|
| Railway API, 1 replica, ~0.5 GB, low CPU | ≈ $5–15/month of usage |
| Vercel frontend + Vercel Authentication "All Deployments" | ≈ $0 at demo traffic. Stop if the dashboard shows an add-on charge |
| Supabase, DNS, Turnstile | $0 |

Not included: the ingestion worker and volume (held), external AI (not authorized).

## Readiness

The environment is ready for testers when all of the following hold:
- H1–H6 checks pass;
- the owner's browser acceptance passes with: login with TOTP, tenant switch, Knowledge Base search, records, sources, deterministic evidence brief (labelled deterministic, not AI), platform status;
- held features show their held state.

## Rollback

Every step is independently reversible (table above). Full rollback:
1. remove the domain and DNS records;
2. restore Deployment Protection;
3. scale Railway to 0;
4. remove the Supabase redirect URL.

No schema, role or data change is part of hosting. Database changes are the separate Q-approvals.
