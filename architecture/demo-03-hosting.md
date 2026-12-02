# DEMO03: persistent API + private Vercel frontend

**Configuration and local container verified; not deployed.** Owner must first confirm an existing Railway service/account may be reused, its region/resources/billing, and the exact Vercel preview project. Do not reuse another project's credentials or deploy over the BRS parser. Read-only inspection of `Documents/BRS/black-raven-parser/railway.json` found only a schema declaration: it establishes no reusable service. Neither Railway nor Vercel CLI, their standard local auth files, nor `RAILWAY_*`/`VERCEL_*` environment credentials were available in this session. No login, hosted writes, push, provisioning or deploy occurred.

## Local verification

```sh
docker build -t bri-demo03-backend:local .
python -m unittest discover -s tests -p test_railway_packaging.py -v
docker run --rm --network none bri-demo03-backend:local python -m pip check
docker run --rm -p 127.0.0.1:8000:8000 bri-demo03-backend:local
# From another terminal: live=200, ready=503 without verified provider/database config
curl --noproxy '*' -i http://127.0.0.1:8000/live
curl --noproxy '*' -i http://127.0.0.1:8000/ready
```

The official Python `3.14.10-slim-bookworm` image was fetched and digest-pinned; all root requirements installed successfully. Runtime is UID/GID 10001, one uvicorn process, no reload, no synthetic authentication, no dotenv loading, no access logging or trusted forwarding headers. Only runtime source, adapter, entrypoint and requirements enter the build; local env, credentials, scripts, fixtures, migrations, frontend, held workflow runners and tests are not copied. Existing domain modules remain in `src/bri`; packaging does not enable their held routes/workers. Startup never migrates or seeds.

## Owner configuration (do not execute until separately authorized)

Railway: select the **owner-confirmed existing backend service**, root directory repository root, config `railway.json`, Dockerfile builder, Docker image CMD (no start override), no pre-deploy command, one replica, no sleep/serverless setting. Use the platform `PORT`; health gate is `/ready`, not `/live`. `/ready` stays 503 without restricted database readiness. It checks the restricted database connection only, not auth: disabled auth can still have `/ready` 200; protected native routes remain unavailable. Health checks gate rollout, not continuous monitoring.

Backend service-only variables:

- `BRI_ENVIRONMENT=hosted-development`, `BRI_AUTH_MODE=disabled` initially, `BRI_DEV_AUTH_ENABLED=false`. Do not switch to `BRI_AUTH_MODE=supabase` for real sign-in until the separate authentication decision and qualified, explicitly Owner-authorized appointment are complete. Provider configuration alone does not clear those gates.
- Approved `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and **restricted `bri_app` `DATABASE_URL` with `sslmode=verify-full`**; never bootstrap/migration/service-role credentials. The hosted launcher rejects any other TLS mode before app import. `PGSSLROOTCERT` defaults to `/app/deploy/supabase-root-2021.crt`, the already approved public Supabase Root 2021 CA used successfully against this exact project in AM9–AM10 and DEMO03. Its DER SHA-256 is `807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa`; the packaging test pins it. The container copies only this public remote-service trust root, read-only to the non-root runtime; no private key or machine-wide trust-store change is included. This avoids an unimplemented Railway file mount and preserves hostname verification. Do not weaken TLS or add `sslrootcert` to the URL (the existing URL allowlist deliberately rejects it). Existing exact development-project/host/port/username/TLS validation remains unchanged. Do not inject a generic Railway PostgreSQL `DATABASE_URL` reference.
- Provision no storage for the accepted read-only surface. No migration or seed is implicitly authorized by readiness failure.

Owner must enable/confirm the backend's public **HTTPS origin** and test real `/ready` before connecting Vercel. API paths remain native (`/v1/...`, `/auth/...`); no prefix stripping or gateway binding is needed. A public origin is not authentication: all protected requests still require the existing verified Supabase bearer/session checks. Do not claim private network connectivity from Vercel to Railway.

Vercel: separate conventional Next.js project with **Root Directory `web`**, private Preview environment and Deployment Protection explicitly enabled. Select `web/vercel.railway.json` via the CLI's local-config option; do not select repository-root `vercel.json` (the separate Services experiment), or the frontend-only fixture config. After approval, an installed/authenticated CLI may use:

```sh
cd web
vercel --local-config vercel.railway.json
```

Set frontend `BRI_UI_AUTH_MODE=supabase` explicitly for a separately approved real-auth deployment; production rejects an omitted mode. This setting does not qualify authentication or appoint an account, and the isolated fictional preview remains the only demonstration route while real-auth gates are held. Set private Preview `BRI_API_ORIGIN` to the **exact confirmed Railway HTTPS origin**, without path, credentials, query, fragment or trailing slash. Leave generated `BRI_VERCEL_BACKEND_URL` unset: it is not mapped to the strict origin setting. Set `BRI_WEB_ORIGIN` to the exact approved frontend HTTPS origin, plus the existing `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` **before the Vercel build**. Public Next.js settings are build-time values; changing only a running process is insufficient. Never put `DATABASE_URL` or backend credentials in `NEXT_PUBLIC_*`, frontend env or CLI arguments. Frontend `/api/bri/...` uses the existing allowlisted server proxy; do not add a blanket rewrite to the public backend. Verify auth, MFA and native protected calls before sharing a preview URL.

## Hosting boundaries

Railway is the preferred *conditional* executable backend lane, not a confirmed available hosting account. Persistent process execution fits existing native subprocess/parser code better than assuming function lifecycle compatibility. Current Vercel Functions have finite duration, default 4.5 MB request bodies (larger bodies require explicit paid-plan/beta settings), and shared descriptor limits; moving Python alone does not remove limits from a Vercel-hosted proxy. No uploads, held workers or storage-backed workflows are enabled here. API is stateless for the accepted database-backed reads. Future filesystem evidence requires explicit durable storage design: Railway container files are not durable storage; volumes are runtime-mounted and their permissions/redeployment constraints need separate non-root qualification. Never fix a volume permission issue by silently switching this image to root.

Official references checked December 2, 2026: Railway docs `builds/dockerfiles`, `config-as-code/reference`, `deployments/healthchecks`, `volumes`; Vercel docs `services`, `functions/limitations`. Current Services supports bindings, but generated URLs are not proof of compatibility with this application's strict HTTPS-origin validator. Local schema/build success does not establish a deployed service, real auth or owner permission.
