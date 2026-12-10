# BRI hosted demonstration — bri.brstudios.nl

Status: **prepared, not executed.** Nothing has been created, purchased, configured, pushed or deployed. Each provider step below is an Owner approval (see "Approval requests").

Source: `cloudy/bri-overnight-delivery`, based on Hermes's DEMO-09 integration candidate `demo/demo09-cloudy-integration` @ `aa092e4`. Pushing any branch to a Git-connected Vercel/Railway project can auto-deploy: **do not connect Git or push until step 1 is approved.**

## Verified account state (read-only, 10 Dec 2026)

- Vercel team `hairlessape-sudos-projects`. Projects: `bri`, `brs-control-centre`, `nod`, `socialadvies-ai`, `black-raven-saas`, `brintelligence`.
- **Existing Vercel project `bri`** (`prj_7TWoqehuRy95JUe8TL22g9o9RBmf`): framework Next.js, Node 26.x, **Git-linked to `HairlessApe-sudo/bri`**.
  - Every push to `demo/demo-03` produced a Preview deployment, most recently `934b8c0`.
  - No production deployment and no custom domain.
  - **No environment variables** are set.
  - Vercel SSO protection covers all deployments except custom domains.
- **Consequence:** pushing any branch to GitHub triggers a Preview build. Pushes need approval (A8) or a branch-ignore rule. Reuse this project rather than creating another. Its Root Directory must be `web` (verify in its settings), and Node should be pinned to 22.x to match the qualified build.
- Domains in the team: `brstudios.nl` (Vercel DNS zone intended; nameservers still at rzone.de), `blackravenstudios.nl`, `brintelligence.nl`. All are verified, and DNS is served by the existing registrar (rzone.de). The `bri` record must be created at the active DNS provider, not in the Vercel zone, unless nameservers move.
- Railway and Supabase project settings could not be read from here (no read access for this session). The Supabase region was taken from the DSN pooler host `aws-1-eu-west-1`.

## Architecture

| Layer | Provider | Runs | Repo config |
|---|---|---|---|
| Frontend | Vercel Pro | Next.js 16 in `web/` | `web/vercel.json` — **Root Directory `web`**. Do not use the root `vercel.json` (it would build a second Python backend). |
| API | Railway Pro | FastAPI `python -m deploy.backend` | `railway.json` + `Dockerfile` (Python 3.14.10, pinned digest, non-root, healthcheck `/ready`) |
| Database + Auth | Supabase Pro | **Existing** project `bwqdyibvuecgthtatrtv`, pooler `aws-1-eu-west-1.pooler.supabase.com` | No new database |

Browser → `https://bri.brstudios.nl` (Vercel) → server-side `/api/bri/*` and `/api/platform/customers/*` → `https://api.bri.brstudios.nl` (Railway) → Supabase as restricted roles with RLS. The browser never receives database credentials or the bearer beyond its own Supabase session cookie.

**Region.** Supabase is in AWS eu-west-1 (Ireland). Put Vercel Functions in `dub1` (Dublin) and Railway in its EU West region. Every page load makes Auth and database round trips, so cross-region latency multiplies (see the performance notes).

## Environment

### Vercel (Production and Preview)

| Variable | Value | Notes |
|---|---|---|
| `BRI_UI_AUTH_MODE` | `supabase` | Startup refuses anything else in production |
| `BRI_API_ORIGIN` | `https://api.bri.brstudios.nl` | Bare HTTPS origin |
| `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` | Recovery callback origin; HTTPS required |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://bwqdyibvuecgthtatrtv.supabase.co` | Public |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | existing publishable key | Never the secret or service-role key |
| `BRI_UI_CUSTOMER_ADMIN_PREPARATION` | *unset* | Held. `qualified` only after approval A3 |
| `BRI_UI_CUSTOMER_LIFECYCLE` | *unset* | Held. `qualified` only after 0006 installation and runtime approval |
| `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` | Cloudflare Turnstile site key (public) | Set together with Supabase Auth CAPTCHA (approval H4); otherwise unset |
| `BRI_CUSTOMER_INVITE_SETUP` | *unset* | Held |
| `BRI_UI_GOVERNED_WORKFLOWS`, `BRI_UI_DEV_IDENTITY` | *must not be set* | Governed workflows are local-only; dev identity is synthetic-only |

Node 22.x. Build is `npm ci && npm run build`, verified locally on this branch.

### Railway (API service)

| Variable | Value | Secret | Notes |
|---|---|---|---|
| `BRI_ENVIRONMENT` | `hosted-development` | no | Binds `0.0.0.0` |
| `BRI_AUTH_MODE` | `supabase` | no | **Override required.** The Dockerfile default is `disabled` |
| `BRI_DEV_AUTH_ENABLED` | `false` | no | |
| `SUPABASE_URL` / `SUPABASE_PUBLISHABLE_KEY` | as above | no | |
| `DATABASE_URL` | existing **`bri_app`** pooler DSN `…?sslmode=verify-full` | **yes** | Any other sslmode or role is refused at startup |
| `BRI_CUSTOMER_LIFECYCLE` | *unset* | no | `qualified` only after 0006 installation + runtime approval |
| `BRI_DB_POOL` / `BRI_DB_POOL_MAX` / `BRI_DB_POOL_TIMEOUT_SECONDS` | *unset* / 8 / 5 | no | `qualified` enables the bri_app-only pool (qualified locally; approval P1). Keep `MAX` within the pooler's per-user connection limit |
| `BRI_CUSTOMER_ADMIN_DATABASE_URL` | *unset* | yes | Dedicated IAM login `bri_customer_admin_api` (DEMO-09 `db/iam_changes/0003–0004`). Set only after approval A3. Without it the endpoint returns 404 |
| `PORT` | Railway-provided | no | |
| `BRI_DEMO05_*` | *unset* | — | Hosted ingestion, worker and private volume stay held |

Never place on any host: owner/`postgres`/`bri_migrator` DSNs, service-role or secret keys, bootstrap/executor credentials.

**Processing services and storage.** None are required for the demo journey (search, records, sources, deterministic briefs, platform status). The CSV ingestion worker and its private non-root volume (Railway volume, $0.15/GB/month) belong to the held 14-file ingestion candidate. They aren't part of this deployment.

### Supabase (settings change, approval A5)

- Auth → URL configuration: add `https://bri.brstudios.nl/**` as a redirect URL. That covers `/auth/callback`, `/auth/invite` and `/auth/update-password`. Change the Site URL only if the demo should become the default. Keep `http://localhost:3103` for local acceptance.
- MFA (TOTP), RLS, roles and rate limits are unchanged.
- If network restrictions are enabled, allow Railway egress (Railway static outbound IPs on Pro).

## Authentication-abuse restriction (prerequisite for public exposure)

Sign-in requests go from the browser directly to Supabase Auth (`/auth/v1/token`). Vercel's firewall never sees them, so the controls must be set at Supabase:

1. Supabase Auth → Attack Protection: enable CAPTCHA with Cloudflare Turnstile (free). Then set `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` on Vercel. The login form sends the single-use token (implemented, inactive until the key is set).
2. Supabase Auth → Rate limits: lower the per-IP sign-in/verify limit for the demo, for example 10 per 5 minutes. The UI honours 429 with a 60-second cooldown and backs off after repeated wrong passwords.
3. TOTP stays mandatory, so a password alone never grants BRI access.
4. Until 1–2 are enabled, keep the Vercel `bri` project behind Vercel Authentication (SSO protection on the custom domain too). Only team members can reach it; for the prospect demo, present from the Owner's session.

## DNS (brstudios.nl, approval A6)

- `bri` CNAME → the target Vercel shows for the project domain.
- `api.bri` CNAME → the Railway custom-domain target. Alternatively use the `*.up.railway.app` domain as `BRI_API_ORIGIN` and skip this record.
- The website (`brstudios.nl`, `blackravenstudios.nl`), BRS Control Centre, parser and n8n records are not touched.

## Health and readiness

| Check | Expect |
|---|---|
| `GET https://api.bri.brstudios.nl/live` | 200 `{"status":"ok"}` |
| `GET …/ready` | 200 `{"status":"ready","database":"ok"}`: read-only `bri_app` check (Railway healthcheck) |
| `GET https://bri.brstudios.nl/login` | 200 |
| `GET https://bri.brstudios.nl/api/bri/v1/me/tenants` without a session | 401 |
| `POST …/api/platform/customers/tenant-synth-noordlicht/initial-administrators` | 404 `held` while the flag is unset |
| Railway logs `[BRI_API_TIMING]` | durations only (`verify_ms`, `principal_ms`, `session_ms`, `authority_ms`, `total_ms`) |

## Rollback

- Vercel: Instant Rollback to the previous production deployment, or remove the `bri` domain from the project. Nothing else depends on it.
- Railway: redeploy the previous image from the service's Deployments list, or scale the service to 0.
- Supabase: the only change is the added redirect URL; remove it. No schema, role or data change is part of this deployment.
- DNS: delete the `bri` / `api.bri` records. TTL 300 is recommended during the demo week.

## Incremental cost (Pro plans already active)

| Item | Estimate |
|---|---|
| Railway API, 1 replica, ~0.5 GB / low CPU | ≈ $5–15/month of usage, largely inside the $20 included credit |
| Vercel frontend | ≈ $0 at demo traffic (within the $20 included credit); +$20/month only for an extra deploying seat |
| Supabase | $0 (existing project, no compute add-on) |
| DNS / subdomain | $0 |

Expected total: **$0–15/month**. Not included: the held ingestion worker and volume, external AI.

## Deployment approval hold — DEMO-09

The production authentication-abuse gate remains open (`governance/authentication-abuse-release-gate.md`). Do not treat provider defaults or a protected Vercel Preview as evidence of server-enforced progressive cooldowns or direct-provider enforcement. Before asking to expose an authenticated hosted demo, confirm the approved access perimeter and independently check the application and directly reachable provider authentication paths. Do not publish a public production login based on this document.

The cost table below is a forecast, not an account-verified spend ceiling. Confirm the selected Railway workspace/project and service region, usage and remaining credit, plus Vercel team, `web` project root, Dublin function configuration and billing controls in private dashboard readback. Obtain an exact incremental spend limit and know what stops when that limit is reached. Never apply shared-workspace controls that could stop other services. An approved read-only demonstration does not activate IAM, ingestion, workers, volumes or AI. Verify the signed-in retrieval corpus separately before claiming an operational demonstration.

## Order of execution (each step needs approval)

1. A1: create the Railway service (EU West) from the reviewed commit, with no auto-deploy from the default branch. Set the variables, then check `/live` and `/ready`.
2. A2: create the Vercel project (Root `web`, region `dub1`), set the variables, deploy a Preview, run the health checks above, then promote.
3. A5: Supabase redirect URL.
4. A6: DNS.
5. Owner browser acceptance on `https://bri.brstudios.nl`, using the same checklist as the local morning acceptance.
