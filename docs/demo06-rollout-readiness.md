# DEMO-06R exact rollout readiness

Status: prepared source plan; NOT an approved executable live packet. No shared-project SQL writes performed.

## Exact target and plan

Project `bwqdyibvuecgthtatrtv`, database `postgres`. Read-only restricted migrator observation on 2026-12-05 found 33 installed rows. Original appointment ledger digest remains `4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133`.

`docs/demo06-rollout-plan.json` records every installed and proposed version/checksum, explicit source paths, order and dependency metadata. Plan digest: `2929f265d0098a49f32f8cc27d17e98071a37887e8f06c400e952bcb63327b15`.

Remaining sequence is 14 files: 0048 compatibility predecessor, then 0030–0040, then 0049_0 hosted compatibility, then 0049 hosted boundary. Final ledger is 47 entries. Migration 0041 is excluded. Historical manifest entries describing private runtime support remain unchanged provenance; the new 0049 proposal supplies separately guarded hosted counterparts without enabling them.

All original source pins were validated against the immutable manifest and existing `/home/black/.local/share/bri-dev-02-am8` supplemental references. Both generated extension outputs bind the reviewed boundary bytes. Focused actual isolated replay passed through 45→46→47 and native onboarding/rollback/retirement/replay. Existing 33-pin first-appointment packet is unchanged and MUST execute/reconcile/retire before rollout. These observations are not authorization to apply.

## Exact remaining Owner actions, in order

1. Dashboard reauthentication and current accepted Owner check for the organization containing the exact project; record signed-in Management identity and organization slug. Manual observation, not machine attestation.
2. Authorize and arrange only the existing restricted temporary `bri_am7_platform_executor` login. Its absence was confirmed read-only. Use existing `scripts/demo04/owner-appointment.md`; fresh ordinary platform password/TOTP proof, hidden private prompt, literal canonical hash consent, Owner permit, dedicated executor call, committed reconciliation and retirement. Do not reset the prepared account or repin its 33-entry digest. No direct identity-table writes.
3. Establish provider full-project backup/recovery readiness privately. Confirm actual retention/recovery coverage and operator access for this project. A BRI-only logical archive does not cover managed Auth, storage objects, provider services, passwords/ACLs or workers.
4. Approve a quiesced BRI-only logical backup through the existing validated Owner libpq service, with existing qualified PG17.12 tools. Configure private services/passfiles without credentials in chat/arguments. Run existing backup and isolated restore wrappers; produce real archive/backup/recovery receipts. These are currently absent, not synthesized.
5. Prepare the real bound rollout packet from that backup's refreshed ledger using the exact explicit extension. Review its source/checksum/backup/recovery bindings and give literal `approve schema rollout <displayed digest>` in the private interactive operator terminal. Do not treat the plan digest above as this later consent digest.
6. Execute through the actual restricted migrator login and existing wrapper. Read back committed exact ledger. Partial/ambiguous results stop for reconciliation and a new backup/packet, never automatic retry or ledger deletion.
7. Separately approve runtime identities, private volume, exact worker enrollment, configuration/enablement and signed live workflow verification. Schema approval does not grant these operations.

## Prepared commands (not executed against shared project)

From the development worktree:

    export PYTHONPATH=.:src
    PY=/mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python
    PG_BIN=/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin
    REFERENCE=/home/black/.local/share/bri-dev-02-am8
    STATE="$HOME/.local/state/bri-demo05"
    SERVICE_FILE="$HOME/.config/bri/pg_service.conf"

After the preceding approval and service/appointment prerequisites:

    "$PY" -B scripts/demo05/operations.py backup --service-file "$SERVICE_FILE" --service bri-demo05-owner --pg-bin "$PG_BIN" --out "$STATE/backup-demo06-01"
    "$PY" -B scripts/demo05/operations.py rehearse-recovery --backup "$STATE/backup-demo06-01" --pg-bin "$PG_BIN"
    "$PY" -B scripts/demo05/operations.py plan --ledger "$STATE/backup-demo06-01/ledger.json" --reference-root "$REFERENCE" --extension scripts/demo05/hosted-extension.json
    "$PY" -B scripts/demo05/operations.py prepare-rollout --ledger "$STATE/backup-demo06-01/ledger.json" --reference-root "$REFERENCE" --extension scripts/demo05/hosted-extension.json --backup "$STATE/backup-demo06-01" --out "$STATE/rollout-demo06-01"
    "$PY" -B scripts/demo05/operations.py apply --packet "$STATE/rollout-demo06-01" --reference-root "$REFERENCE" --service-file "$SERVICE_FILE" --service bri-demo05-migrator --pg-bin "$PG_BIN"

Do not run the above as a blanket approval. The existing wrapper checks private files, services, exact target, appointment receipt/retirement, archive scope, source checksums and interactive consent. The plan is ready for Owner review, but final executable packet is intentionally blocked until real prerequisites exist.

## Runtime permissions

Existing read-only app remains `bri_app`; do not provision owner/service-role runtime credentials. The extension requires exact restricted logins and grants only the declared hosted entrypoints to `bri_csv_intake`, `bri_csv_worker`, `bri_xlsx_submitter`, `bri_xlsx_worker`, `bri_xlsx_reviewer`, `bri_csv_reader`, and `bri_classification_catalogue` as relevant. No original private-entrypoint EXECUTE, role ownership, elevated flags or unapproved memberships. SQL independently rechecks login qualification. Worker enrollment is exact tenant/format and initially empty; native customer permissions and two-account review remain mandatory. Approved runtime variable contracts: `docs/demo05-hosted-contract.json` and `docs/demo05-hosted-ingestion.md`.

A15 reporting/A18 unified runtime gates remain closed. Held publication, implicit knowledge access, real-customer data, Zilvermeer changes, AM15/A19.3 qualification and n8n remain excluded.
