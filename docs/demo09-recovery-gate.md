# DEMO-09 recovery gate — development project bwqdyibvuecgthtatrtv

## Required evidence before IAM writes

Owner: in Supabase Database Backups, record project ref, successful recovery point ID/UTC timestamp, restore method available on the current subscription, and the maximum accepted data-loss interval. Keep screenshots/exports private. Confirm where provider Auth, IAM owner helpers and grants can be recovered, and whether private document objects exist and have separate backups. Do not start a hosted restore. A Pro subscription is not evidence that a specific snapshot exists or is restorable.

BRI: capture a new, private custom-format archive of `bri` schema and data using the existing project-pinned, verify-full service profile. Live read-only catalog preflight returned 33 ledger rows and no catalog-tracked external archive dependencies. That does not prove procedural dependency closure or that a backup exists. Record the archive SHA-256, UTC capture time, matching ledger and `recovery.json` receipt. Keep the Owner-side `bri_iam_owner` helper definitions and applicable ACLs in the recovery inventory (not in this archive). No customer contents or credentials in reports.

## Exact local procedure

Run in `/home/black/.local/share/bri-demo08/demo09-operations`. Owner supplies the path and section name of an existing private mode-0600 libpq service profile (verify-full `postgres` connection to the pinned project using a private passfile). The output is a fresh path under private WSL storage, not a Windows share, source tree, or synced directory. Clear inherited `PG*`, `LD_*` and TLS key logging settings before the rehearsal.

```
P=/mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python
PG17="$HOME/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin"
umask 077
export PYTHONPATH=.:src
"$P" -B scripts/demo05/operations.py backup --service-file "$PRIVATE_SERVICE_FILE" --service "$PRIVATE_SERVICE_NAME" --pg-bin "$PG17" --out "$FRESH_PRIVATE_BACKUP_PATH"
"$P" -B scripts/demo05/operations.py rehearse-recovery --backup "$FRESH_PRIVATE_BACKUP_PATH" --pg-bin "$PG17"
```

The rehearsal starts a disposable cluster on a private Unix socket, with TCP disabled. It uses a fresh recovery database, NOLOGIN placeholders, a strict `bri` restore, no original ownership or ACLs, and teardown on completion. Pass only with exit 0, private receipt bound to archive SHA-256 and project, exact 33-row ledger, no catalog-tracked external dependency, and no provider schemas restored. The previous tool's AM7 appointment field may be null on a DEMO-07-bootstrapped target; use the independently verified DEMO-07 consumption/audit receipt rather than treating that legacy field as authority. Preserve the archive per Owner custody and retention requirements.

## Scope and approvals

Local restore uses existing tooling, no new project, no hosting purchase; local disk and potentially metered source network traffic only. No claim that this recovers Auth accounts/MFA, platform settings/secrets, storage object bytes, owner roles or ACLs. Full project recovery needs the provider recovery point, a supported provider recovery path, and separate coverage for objects and project configuration. A hosted clone/restore or additional backup feature may incur charges and must not be used without approval. Never restore over this operational project.

Only after recovery is verified: seek separate approval to create `bri_customer_admin_api`, then separate approval to install manifest `b7dd838903d9668b2e04888c04ff0bcaef695ac04063a46fe2dd319f8012354c`. Use the independently accepted installation packet. Keep the runtime disabled until post-install verification and separate enablement approval.
