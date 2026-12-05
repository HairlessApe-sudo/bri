# DEMO-06R no-spend hosting assessment

2026-12-05. No deployment, resource creation, paid plan, billing setting or n8n change.

## Observed account blocker

The existing Railway dashboard was opened read-only in the available browser. It displays the login page; the browser vault has no saved logins. Current workspace allowance, usage breakdown, project/service IDs and billing exposure therefore could not be inspected. The reported allowance consumption is unresolved, not diagnosed. No claim that capacity exists or that another service caused consumption.

Owner's smallest action: sign in to the existing Railway account privately, identify the dedicated BRI development target and inspect workspace Usage/Billing with current included credit, consumption, renewal and overage behavior. Do not alter workspace-wide controls that could stop n8n or unrelated services. A subscription alone is not no-spend evidence. Separate provider authentication/target/capacity from permission to deploy.

## Comparison

| Route | Fit | Blocking limits / decision |
| --- | --- | --- |
| Existing Railway dedicated BRI container | Shortest full-function route if existing allowance is demonstrably sufficient. Reuses Dockerfile, FastAPI supervisor and approved private persistent volume design. | Account/target/allowance unknown. Verify actual effective non-root mount permissions, one replica and persistent storage; do not run the application as root as a shortcut. No deployment before no-additional-charge capacity confirmation. |
| Vercel Python/FastAPI Functions | Existing packaging supports the read-only request surface; frontend can stay on Vercel. | Finite invocation lifetime and default 4.5 MB request limit (including frontend proxy) do not qualify a persistent worker/private-originals volume. Existing subprocess/supervisor/storage lane must not be relabelled serverless-compatible. No rewrite merely for provider fit. Paid/beta higher limits do not establish authorized capacity. |
| Render Free container | Potential future read-only demonstration host, not selected/provisioned. | Official free-service docs state idle spin-down and ephemeral filesystem; no free persistent disk. Thus not a drop-in full CSV/XLSX processing lane with retained originals/persistent workers. Service sleep/cold start can exceed frontend timeout. No new database or account created. |
| Temporary local operation | Working now on loopback, same authoritative hosted Supabase. No new service expenditure. | Laptop sleep/restart stops availability; not reachable from Mac Mini via its loopback; no public HTTPS origin, redundancy or hosted worker/storage qualification. Do not silently add a tunnel or LAN exposure. |

## Shortest supported online route

1. Finish real local platform admission and owner-approved schema/runtime prerequisites.
2. Owner verifies the existing dedicated Railway target and bounded no-additional-charge capacity. If unavailable, keep local operation rather than buy resources.
3. Reuse committed Docker/backend and existing reviewed operations/volume initialization runbooks; no new DB, no n8n repurposing, no arbitrary root runtime.
4. Verify actual backend HTTPS `/ready`, protected native admission and exact deployment SHA/configuration. Configure Vercel Preview's exact server-side `BRI_API_ORIGIN`, build-time public Supabase configuration and approved frontend HTTPS origin/protection.
5. Independently verify the deployed URL, auth, worker/storage lifecycle and intended supported workflows. A green build or public health URL is not completion.

This assignment does not authorize execution of steps requiring the unmet Owner gates. Backend online URL is currently unavailable.

## Fresh official references

Retrieved through current official-domain search results on 2026-12-05; direct extraction tool was unavailable, so no claimed full-document audit:

- https://vercel.com/docs/functions/limitations — invocation lifetime and default body limits.
- https://vercel.com/docs/functions/runtimes/python — native FastAPI Python entrypoint support.
- https://docs.railway.com/pricing/cost-control — separate usage controls and workload shutdown consequences; soft alerts are not hard limits.
- https://docs.railway.com/volumes/reference — persistent volume lifecycle and replica/non-root caveats.
- https://render.com/docs/free — free-service idle spin-down, ephemeral filesystem, no persistent disk.

Existing detailed candidate/provider procedures remain `docs/demo05-hosting.md` and `architecture/demo-03-hosting.md`; their historical verification dates are not new account observations.
