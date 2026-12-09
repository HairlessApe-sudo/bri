# BRI demonstration deployment — bri.brstudios.nl

Status: **prepared, not executed.** No Vercel project, Railway service, DNS record, Supabase setting or secret has been created or changed. Each step below that touches a provider needs separate Owner approval.

Branch: `cloudy/bri-functional-delivery` (based on `demo/demo-03` @ `934b8c0`, DEMO-07). Hermes's DEMO-08 baseline `7405fa8` is not on GitHub; rebase onto it before deploying.

## Topology

| Layer | Provider | What runs | Config already in repo |
|---|---|---|---|
| Frontend | Vercel (Pro) | Next.js 16 app in `web/` | `web/vercel.json` (project Root Directory = `web`) |
| Backend | Railway (Pro) | FastAPI via `python -m deploy.backend` | `railway.json` + `Dockerfile` (Python 3.14.10, non-root, healthcheck `/ready`) |
| Database + Auth | Supabase (Pro) | **Existing** project `bwqdyibvuecgthtatrtv` | none — no new database |

Request path: browser → `https://bri.brstudios.nl` (Vercel) → server-side proxy `/api/bri/*` → `https://<railway-domain>` (FastAPI) → Supabase Postgres as restricted `bri_app` with RLS. The browser never receives database credentials. The backend is only called server-to-server, so no CORS configuration is needed.

Use **`web/vercel.json` with Root Directory `web`**. Do not use the root `vercel.json` (Vercel Services with a Python backend), which would duplicate the Railway backend.

## Environment variables

### Vercel — frontend (Production and Preview)

| Variable | Value | Secret | Notes |
|---|---|---|---|
| `BRI_UI_AUTH_MODE` | `supabase` | no | Required in production; anything else is refused at startup. |
| `BRI_API_ORIGIN` | `https://<railway-public-domain>` (e.g. `https://api.bri.brstudios.nl`) | no | Must be a bare HTTPS origin: no path, query or credentials. |
| `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` | no | Builds the password-recovery callback. HTTPS required. |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://bwqdyibvuecgthtatrtv.supabase.co` | no | Public. |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | existing publishable key | no (public) | Publishable key only — never the secret or service-role key. |
| `BRI_CUSTOMER_INVITE_SETUP` | *(unset)* | — | Held. `qualified` enables invitation completion; leave unset until Hermes qualifies it. |
| `BRI_UI_GOVERNED_WORKFLOWS` | *(unset)* | — | Has no effect on Vercel: governed submission/review is local-only by design. |
| `BRI_UI_DEV_IDENTITY` | *(must not be set)* | — | Synthetic development only. |

Runtime: Node.js 22.x (build verified with Node 22.23.5, `npm ci && npm run build`).

### Railway — backend

| Variable | Value | Secret | Notes |
|---|---|---|---|
| `BRI_ENVIRONMENT` | `hosted-development` | no | Dockerfile default. Binds `0.0.0.0`. |
| `BRI_AUTH_MODE` | `supabase` | no | **Override required** — Dockerfile default is `disabled`. Supabase auth is accepted only in `hosted-development`. |
| `BRI_DEV_AUTH_ENABLED` | `false` | no | Dockerfile default; never true when hosted. |
| `SUPABASE_URL` | `https://bwqdyibvuecgthtatrtv.supabase.co` | no | Used to verify JWT issuer and TOTP AMR. |
| `SUPABASE_PUBLISHABLE_KEY` | existing publishable key | no | |
| `DATABASE_URL` | existing restricted **`bri_app`** DSN, ending `?sslmode=verify-full` | **yes** | Startup refuses any other sslmode. Same DSN the running DEMO-07 backend uses. Never an owner/postgres DSN. |
| `PORT` | provided by Railway | no | Read by `resolve_server_bind`. |
| `PGSSLROOTCERT` | `/app/deploy/supabase-root-2021.crt` | no | Set in the Dockerfile. |
| `BRI_DEMO05_*` | *(unset)* | — | Hosted CSV/XLSX ingestion, its worker and its volume stay **held** (not activated). |

Not to be placed on Railway or Vercel: infrastructure/owner DSNs, Supabase secret or service-role keys, bootstrap executor credentials, provider admin keys.

Runtime: Python 3.14.10 container (pinned digest). Dependencies: `requirements.txt` (FastAPI 0.162.5, uvicorn 0.54.0, psycopg 3.3.9 binary, httpx, pypdf, openpyxl, defusedxml). One replica; `/ready` performs a read-only `bri_app` check.

### Supabase — existing project (settings change, requires approval)

- Auth → URL Configuration: add `https://bri.brstudios.nl` as Site URL (or keep the current one and add it as an additional redirect URL) and allow `https://bri.brstudios.nl/auth/callback` and `https://bri.brstudios.nl/auth/invite`.
- No migration, role, policy, MFA or rate-limit change is required for this deployment. Mandatory TOTP and RLS remain as they are.
- Network restrictions, if enabled, must allow Railway egress. Railway Pro static outbound IPs are optional.

## DNS (brstudios.nl, requires approval)

- `bri.brstudios.nl` → CNAME to the value Vercel shows for the project domain.
- Optional `api.bri.brstudios.nl` → CNAME to the Railway custom-domain target. A `*.up.railway.app` domain also works for `BRI_API_ORIGIN`.
- Existing BRS website and BRS Control Centre records are not touched.

Later production move to `app.brintelligence.nl` needs: domain added in Vercel, `BRI_WEB_ORIGIN` updated, Supabase redirect URL added, and — per the backend guard — an approved production Supabase project. Today the backend refuses Supabase auth outside `hosted-development`.

## Deployment order (each step needs approval)

1. Rebase this branch onto Hermes's DEMO-08 baseline and re-run `npm test`, `npm run typecheck` and the focused Python suites.
2. Railway: create service from repo (root `railway.json`) in an EU region close to the Supabase project, then set the variables above. Wait for `/live` 200 and `/ready` 200 `database=ok`.
3. Vercel: create project, Root Directory `web`, set the variables above, deploy a Preview, then smoke-test login (password + TOTP), `/platform-administration/customers` and an unauthenticated `/api/bri/v1/me/workspace` → 401.
4. Supabase redirect URLs, then DNS, then promote to Production.

## Incremental cost (all three Pro subscriptions already active)

| Item | Estimate | Basis |
|---|---|---|
| Railway backend, 1 replica | ≈ $0–$15 / month over the existing plan | Pro includes $20/month usage. Idle FastAPI ≈ 0.25–0.5 GB RAM (≈ $2.50–$5) plus low CPU. Egress $0.05/GB. |
| Vercel frontend | ≈ $0 / month for demo traffic | Within Pro's included $20 credit. No extra seat unless a new deploying member is added ($20/seat). |
| Supabase | $0 incremental | Existing project, no new database or compute add-on. |
| Domains | $0 | Subdomain of an existing domain. |

Expected total: **$0–$15 / month** while demo traffic is low. Activating hosted ingestion (worker + Railway volume at $0.15/GB/month) or external AI would add cost and stays held.

## Readiness checklist

- [x] Frontend builds in production mode with `BRI_UI_AUTH_MODE=supabase` and an HTTPS backend origin.
- [x] Backend container definition, healthcheck and TLS-verified DB transport already exist.
- [ ] DEMO-08 baseline rebase (Hermes's local work).
- [ ] Noordlicht customer administrator accounts onboarded (Hermes) — needed before customer Knowledge or Decision Support can be shown with live data.
- [ ] Authentication-abuse production gate remains OPEN (server-side failed-login cooldown). Acceptable for a supervised demo only if the Owner explicitly accepts it.
- [ ] Owner approval for each provider step above.
