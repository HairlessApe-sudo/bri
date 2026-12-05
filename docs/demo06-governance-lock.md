# DEMO-06R governance-lock permission investigation

Read-only investigation, 2026-12-05. No grants, role rearming, permit writes, function changes, migrations or bypasses were applied. Evidence: `/home/black/.hermes/evidence/BRI/DEMO-06R/governance-lock-readonly.json`.

## Established cause

The existing generated Owner SQL assumes a superuser-like `postgres` connection can invoke private functions, grant their execution and write the permit. The actual hosted Supabase `postgres` role is not that fixture superuser. Its BYPASSRLS flag does not confer missing function/table privileges.

Actual installed ownership/ACLs:

| Object | Owner / execution mode | Effective `postgres` rights |
| --- | --- | --- |
| `bri.lock_user_provisioning_governance()` | `bri_migrator`, SECURITY INVOKER | EXECUTE false |
| `bri.am7_prefix_matches(boolean)` | `bri_migrator`, SECURITY INVOKER | EXECUTE false |
| `bri.am7_execute(uuid,jsonb)` | `bri_migrator`, SECURITY DEFINER | EXECUTE false |
| `bri.client_governance_fence` | `bri_migrator`, forced RLS | SELECT true; UPDATE/INSERT false |
| `bri.am7_permit` | existing restricted custody | SELECT true; INSERT/DELETE false |

The lock intentionally performs a real UPDATE on the governance fence, not an interchangeable advisory lock. Therefore simply granting EXECUTE on the lock would still leave UPDATE unavailable. It would also leave the prefix check and permit/grant custody unresolved. Do not fix each error by granting progressively broader privileges to postgres or a runtime role.

The provider-managed `bri_migrator → postgres` membership edge is ADMIN true, INHERIT false, SET false, granted by `supabase_admin`. It does not let the `postgres` session inherit migrator authority or `SET ROLE bri_migrator`. Do not alter/remove the provider-managed edge. The current `postgres` role has BYPASSRLS, CREATEROLE and INHERIT but no SUPERUSER; these flags do not make it the object owner.

The original accepted migration 0018 defines/restricts the lock. Supplemental 0044 assigns permit custody to the existing `bri_migrator` policy and keeps the entrypoints private until a request-specific grant. The separate restricted migrator login already has owner execution rights. No historical checksum/source needs to be changed to explain this defect.

A separate actual-login read-only check on 2026-12-05 confirmed `bri_migrator` is LOGIN/NOINHERIT, connection limit 2, without elevated flags, and has only the exact allowed provider-managed membership edge. Its lock/fence/prefix/permit custody and command grant-option privileges all read back true; existing forced-RLS policies cover fence/permit custody. No lock or state mutation was invoked. Evidence: `/home/black/.hermes/evidence/BRI/DEMO-06R/governance-custodian-readonly.json`. This verifies existing capabilities, not a corrected operational packet or permission to appoint.

## Smallest supported authority path to prepare after authentication

Separate the verified human Management Owner and read-only receipt observer from the SQL object-owning custodian. Reuse the **actual restricted `bri_migrator` login** for its existing exact governance-fence/permit/grant custody, not `SET ROLE` and not an unrestricted credential. This is a proposed correction to operational ceremony routing, NOT permission to run migrations or a completed qualification.

Before that route can be used:

1. Preserve exact human Owner Dashboard identity, exact operation/request hash consent, original 33-entry ledger pin, native password/TOTP freshness and exact intended UUID. Database login identity is not Owner consent.
2. Qualify an operational packet whose issuer executes as the actual pinned restricted migrator, with exact role flags/connection limit/memberships and checksums, and still takes the existing real governance lock. Existing SQL currently hard-requires `session_user='postgres'`; merely changing a service alias would fail and is not an approved solution.
3. Keep the dedicated temporary executor unchanged: command/schema-only capability, exact short-lived permit, native binding/audit/consumption and original `am7_execute` implementation. Never execute the appointment as the migrator or postgres.
4. Split reconciliation correctly: independently authorized Owner read-only audit/identity observation, custodian-owned grant/permit retirement under the real fence, and authorized role administrator NOLOGIN/session retirement. Forced RLS can hide audit rows from the migrator, so do not widen audit policies or infer missing rows are absent.
5. Rehearse this exact hosted-like restricted-owner privilege profile in an isolated database, including successful appointment, failed audit rollback, response-loss reconciliation, cancellation, repeat denial and all authority retirement. Tests using the isolated cluster's superuser as the Owner do not prove this custody route.
6. Obtain a bounded independent review of the material operational correction and explicit approval of its exact execution route. No new permanent authority, schema routine, direct identity-table manipulation or migration is required merely to investigate/prepare the route.

Current reset work does not implement or authorize this routing correction. The temporary executor remains NOLOGIN, with no BRI schema USAGE, no `am7_execute` EXECUTE, zero active sessions and no permit or consumed appointment. Preserve that state while password authentication is recovered.
