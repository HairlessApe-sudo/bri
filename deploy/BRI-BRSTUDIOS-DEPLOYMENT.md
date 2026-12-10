# BRI hosted development — https://bri.brstudios.nl

Hosted development/demo environment, restricted to authorized testers. Not commercial production. Vercel Production designation, a dedicated Railway API, and the existing Supabase development project `bwqdyibvuecgthtatrtv`.

**Deploy exactly the commit named in the current delivery report.** Hosting does not depend on the database extensions 0005–0008: the customer lifecycle, suspension, recovery and preparation features stay disabled (unset flags, API 404) until those extensions are separately installed and qualified.

## Verified facts (10 Dec 2026)

| Item | State |
|---|---|
| Plans | Vercel, Railway and Supabase are **Pro** (Owner). Vercel usage charges 1 Nov–10 Dec: none |
| Vercel project | `bri` (`prj_7TWoqehuRy95JUe8TL22g9o9RBmf`): **H0 applied 10 Dec 16:0x** — Vercel Authentication `all`, Root Directory `web`, Node 22.x; no deployment, no domain, no env vars |
| Vercel Authentication "All Deployments" | No paid add-on. Testers: Vercel users granted through access requests (Pro; Hobby would be limited to one) |
| Vercel preview builds | Every push builds a Preview (protected; no Preview env vars, so previews cannot reach the API) |
| DNS | `brstudios.nl` at the registrar (rzone.de nameservers) |
| Supabase Auth | `disable_signup=false` (public signup **on**); the invite endpoint has no signup check (Supabase Auth source), so invitations keep working with signup off |
| Supabase CAPTCHA | Covers sign-in, sign-up and password reset; the BRI login form already sends `captchaToken` when `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` is set |
| Railway | Workspace `hairlessape-sudo's Projects` (`cabf3937-f3cd-45b2-9af5-eda879a27129`), 2 existing projects not touched: `black-raven-parser` (parser, Europe West, ~0.7 GB RAM) and `gracious-presence` (n8n, Postgres, Redis). BRI gets its **own new project**. Usage price ≈ $10 per GB-RAM-month, ≈ $20 per vCPU-month, egress $0.05/GB; Pro includes $20 usage per month |
| API image | Docker build context fixed (the Dockerfile copied a file the `.dockerignore` excluded) |

## Protection per surface

| Surface | Protection |
|---|---|
| Frontend `bri.brstudios.nl` and all `*.vercel.app` URLs | Vercel Authentication, **All Deployments**: only the Owner and granted testers reach any page |
| Railway API (public HTTPS URL) | **Edge gate**: every path except `/live` and `/ready` returns 404 without the server-only `x-bri-edge-token` that only the Vercel server sends (`BRI_API_EDGE_TOKEN`, ≥ 32 characters, identical in both). The API refuses to start in the hosted Supabase mode without it. Behind the gate: Supabase JWT, aal2/TOTP, BRI session, tenant authorization, RLS |
| Supabase Auth endpoints (public by design: browser → Supabase) | Signup **off**; CAPTCHA (Turnstile) on sign-in and password reset; per-IP sign-in rate limit; mandatory TOTP (aal2) for every BRI operation; accounts only by invitation/Owner provisioning |
| Database | Runtime only as `bri_app` (`sslmode=verify-full`, role asserted at connect); no owner/migrator/service-role credential on any host |

## Exact origins and callbacks

- Frontend origin: `https://bri.brstudios.nl` (`BRI_WEB_ORIGIN`)
- API origin: the Railway-generated `https://<service>.up.railway.app` (`BRI_API_ORIGIN`). No `api.bri` domain: only the Vercel server calls the API (server-to-server, TLS by Railway), browsers never do, so a public API name adds DNS work and exposure without benefit.
- Supabase **Site URL**: `https://bri.brstudios.nl` (invitation template uses `{{ .SiteURL }}/auth/invite#token_hash=…`)
- Supabase **Redirect URLs**: add exactly `https://bri.brstudios.nl/auth/callback**` (the only redirect the app issues: `/auth/callback?next=/auth/update-password`). Keep the existing localhost entries; no domain-wide wildcard.

## Environment

**Vercel — Production scope only** (Preview stays empty):

| Variable | Value | Type |
|---|---|---|
| `BRI_UI_AUTH_MODE` | `supabase` | plain |
| `BRI_API_ORIGIN` | Railway-generated origin | plain |
| `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` | plain |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://bwqdyibvuecgthtatrtv.supabase.co` | plain |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | existing publishable key | plain |
| `NEXT_PUBLIC_BRI_TURNSTILE_SITE_KEY` | Turnstile site key (with Supabase CAPTCHA on) | plain |
| `BRI_API_EDGE_TOKEN` | shared secret (same value as Railway) | **sensitive** |
| `BRI_UI_CUSTOMER_*`, `BRI_UI_GOVERNED_WORKFLOWS`, `BRI_UI_DEV_IDENTITY`, `BRI_CUSTOMER_INVITE_SETUP` | **unset** | — |

**Railway `bri-api`:**

| Variable | Value |
|---|---|
| `BRI_ENVIRONMENT` | `hosted-development` |
| `BRI_AUTH_MODE` | `supabase` |
| `BRI_DEV_AUTH_ENABLED` | `false` |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | as above |
| `DATABASE_URL` | existing `bri_app` Session Pooler URL `postgresql://bri_app.bwqdyibvuecgthtatrtv:<password>@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full` (secret) |
| `BRI_API_EDGE_TOKEN` | shared secret (secret) |
| `BRI_DB_POOL` | unset at first deploy |
| lifecycle, ingestion (`BRI_DEMO05_*`), AI | **unset** |

Generate the edge token on your machine, never in chat: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

## Ordered actions (each one approval)

| # | Action | Who | Exact steps | Check | Rollback |
|---|---|---|---|---|---|
| **H0** | **Protect first** | Cloudy (Vercel connector) | Project `bri`: Vercel Authentication → **All Deployments**; Root Directory `web`; Node 22.x. No deployment | Settings readback; preview URL shows the Vercel login wall | restore `all_except_custom_domains` |
| H1 | Supabase Auth hardening | Owner (dashboard → Authentication) | Sign In / Providers: **Allow new users to sign up = off**. Attack Protection: CAPTCHA Turnstile with the secret key; Rate limits: sign-in/sign-up 10 per 5 min per IP. URL Configuration: Site URL + Redirect URL above | a sign-up call returns "Signups not allowed"; sign-in without CAPTCHA token refused | revert each toggle |
| H2 | Railway API | Owner (or Cloudy once the Railway connector is connected) | New project, region **EU West**, service `bri-api`, source pinned to the exact commit (no deploy on push); service caps 1 GB / 1 vCPU. From a clean checkout of the commit: `railway link` → set variables above → `railway up --service bri-api --detach` | `curl https://<svc>.up.railway.app/live` → 200; `/ready` → 200 `database: ok`; `/v1/me/tenants` without token → **404** | scale to 0 / delete service |
| H3 | Vercel Production env | Owner sets `BRI_API_EDGE_TOKEN` (sensitive); Cloudy sets the plain values | values above, Production only | env readback (names only for secrets) | delete vars |
| H4 | Production deployment | Cloudy | Requires the commit on GitHub: approve a push of `cloudy/bri-demo09-delivery` (builds one protected Preview), then Cloudy creates the Production deployment of that exact SHA without the domain, checks it, promotes it | `/login` 200 behind the wall; API calls succeed only from the server | instant rollback / unpromote |
| H5 | Domain + DNS | Cloudy adds `bri.brstudios.nl` to project `bri`; Owner adds at rzone.de: `bri` CNAME → Vercel target (TTL 300) | — | certificates issued; wall shown on `https://bri.brstudios.nl` | delete records/domain |
| H6 | Testers | Owner | Approve each tester's Vercel access request; invite BRI accounts through the supported invitation workflow | each tester: Vercel wall → BRI login → TOTP | revoke access; suspend principal |

After H4/H5 Cloudy runs the hosted verification (HTTPS, health, login, MFA, workspace, navigation, refresh, logout, unauthorized denial) and measures hosted latency.

## Cost (incremental)

| Item | Estimate |
|---|---|
| Railway (Pro): BRI API capped at 1 GB / 1 vCPU, expected ~0.3–0.5 GB, low CPU ≈ $4–8/month of usage. With the parser (~0.7 GB) this most likely stays inside the $20 included usage, so ≈ $0 incremental; worst case at the caps ≈ $30/month |
| Vercel (Pro, existing seat) | ≈ $0: demo traffic is far inside Pro's included usage |
| Supabase, DNS, Turnstile | $0 |
| Spend control | Railway: Workspace → Usage → Set Usage Limits: compute email alert + **hard limit** (workloads go offline at the limit, so set it above the parser's need, e.g. alert $25 / hard $40). Service caps 1 GB / 1 vCPU. Vercel Pro: Spend Management amount with notification |

## Rollback

Every action is reversible independently (table). Full rollback: remove the DNS records and domain, scale Railway to 0, keep All Deployments protection on. No schema, role or data change is part of hosting.
