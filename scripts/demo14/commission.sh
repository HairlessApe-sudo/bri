#!/usr/bin/env bash
# DEMO-14 Phase A commissioning — run by the Owner in WSL, one phase at a time, in this order:
#   check -> baseline -> login -> preflight -> install-core -> install-insight -> verify
# resume = check -> preflight -> install-core -> install-insight -> verify in one run (DEMO-14 A5 recovery), and only
# after a binding qualification log for REV with every A5 check is present in the handover folder.
# Each phase refuses to start unless the previous one completed; any failure stops at once.
# No credential is read, printed or logged: connections use the existing private libpq service
# file + passfile (validated before use); the login password is typed only at psql's \password.
# Live mutations happen only in: login (role creation), install-core, install-insight.
# reconcile-login is read-only: it records an earlier committed login phase after verifying the role in the database.
# Install: scripts/demo14/commission.sh and scripts/demo14/services.py into one private directory.
set -Eeuo pipefail
umask 077

REV=26bbec849dd7dd548804817a1278036e92f20a25
CORE_DIGEST=6d12dcc5bf79e7a114d4aba9d298df1982c5fea409584b91d78a0905f8c654e9
INSIGHT_DIGEST=2dcc946a511c49b2e1692f2b2dd6a1701adcd742e28170f91f6ecc8d29b65a96
IAM_DIGEST=255eaff15b37f2fa5cf55900eeb15d5132b0fd71952af9bd7eb2a179a4844f7a
AUTHORITY_DIGEST=aa5d365e9d1c302dd1e552712020a49c947cc2cffc52efe887fdd14141e083c8
ONBOARDING_DIGEST=178d12e38ec05279794423eafccaf38cd10ff932a0eb1f8b566b2462eb73e71a
COMMUNICATIONS_DIGEST=9c753a0405a0c081eba3de2750c74bf2d99be10eab2457c7620ffd1b43a67bea
WORKSPACE_DIGEST=cc50ef62da2322863a20c2ca8688aeb215dfe68c26eccab32c49df9fce888f7c
COMMERCIAL_DIGEST=pending-db7-package
WT="$HOME/.local/share/bri-demo08/demo12-qualification"
SVC="$HOME/.config/bri/pg_service.conf"
OWNER=bri-demo04-owner
PGROOT="$HOME/.local/share/bri-tools/postgresql17/root/usr"
PGBIN="$PGROOT/lib/postgresql/17/bin"
PGLIB="$PGROOT/lib/x86_64-linux-gnu"
STATE="$HOME/.local/state/bri-demo14-commission"
HANDOVER=/mnt/c/Users/black/Documents/BRS/BRI/handover
LOG="$HANDOVER/demo14-commission.log"

phase="${1:-}"
case "$phase" in check|baseline|login|reconcile-login|preflight|install-core|install-insight|verify|resume|install-authority|install-onboarding|install-releases|install-communications|install-workspace|install-commercial) ;;
  *) echo "usage: $0 check|baseline|login|reconcile-login|preflight|install-core|install-insight|verify|resume|install-authority|install-onboarding|install-releases|install-communications|install-workspace|install-commercial" >&2; exit 2 ;; esac

mkdir -p "$STATE" "$HANDOVER"; chmod 700 "$STATE"
log()  { printf '%s [%s] %s\n' "$(date -u +%FT%TZ)" "$phase" "$*" | tee -a "$LOG"; }
stop() { log "STOP: $*"; exit 1; }
trap 'log "STOP: command failed at line $LINENO; nothing further runs (no automatic retry)"' ERR
need() { [ -f "$STATE/$1.ok" ] || stop "phase '$1' has not completed"; }
complete() { : > "$STATE/$phase.ok"; log "PHASE COMPLETE"; }
[ ! -f "$STATE/$phase.ok" ] || [ "$phase" = check ] || [ "$phase" = preflight ] || [ "$phase" = verify ] \
  || stop "phase already completed; it is not repeated"

# Common, every phase: exact clean qualified worktree, verified environment, no inherited overrides.
for v in $(compgen -e); do
  case "$v" in PG*|SSLKEYLOGFILE|LD_PRELOAD|LD_AUDIT|LD_LIBRARY_PATH) stop "unset $v first" ;; esac
done
cd "$WT" || stop "worktree $WT missing"
[ "$(git rev-parse HEAD)" = "$REV" ] || stop "worktree is not at $REV"
[ -z "$(git status --porcelain)" ] || stop "worktree has local changes"
PY="$WT/.venv/bin/python"; [ -x "$PY" ] || stop "verified Python environment missing"
export PYTHONPATH=.:src
# Service discovery: scripts/demo14/services.py, installed next to this script and pinned by hash.
# It validates both services (private 0600 file, exact host/user for this project, verify-full,
# absolute CA, private passfile, no options) and resolves exactly one bri_migrator service
# (pooler user bri_migrator.<ref> or direct user bri_migrator); BRI_MIGRATOR_SERVICE picks one of
# several. It prints the service name only.
HELPER="$(dirname "$(readlink -f "$0")")/services.py"
HELPER_SHA256=32f2bfd50fb63ce38bc2daff145eaa85c44019e59d8ef113ad59f17c1be1a8dc
[ "$(sha256sum "$HELPER" 2>/dev/null | cut -d' ' -f1)" = "$HELPER_SHA256" ] || stop "services.py missing or not the reviewed version"
MIGRATOR=$("$PY" "$HELPER" resolve "$SVC" "$OWNER") || stop "service file validation failed (see message above)"
installer() { "$PY" scripts/demo13/customer_admin_install.py "$@" --service-file "$SVC" --owner-service "$OWNER" --migrator-service "$MIGRATOR"; }
last_json() { grep '^{' "$1" | tail -1; }
# Read-only: prints "exists|attributes_ok|provider_edge_only" for bri_customer_admin_api, e.g. t|t|t.
role_readback() {
  env -i HOME="$HOME" PATH=/usr/bin:/bin LD_LIBRARY_PATH="$PGLIB" PGSERVICEFILE="$SVC" \
    "$PGBIN/psql" "service=$OWNER" -X -q -A -t -v ON_ERROR_STOP=1 -c 'BEGIN TRANSACTION READ ONLY' -c "
SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bri_customer_admin_api') AS role_exists,
       coalesce((SELECT rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
                        AND NOT rolreplication AND NOT rolbypassrls
                   FROM pg_roles WHERE rolname = 'bri_customer_admin_api'), false) AS attributes_ok,
       (SELECT count(*) = 1 AND coalesce(bool_and(r.rolname = 'bri_customer_admin_api' AND m.rolname = 'postgres'
                 AND g.rolname = 'supabase_admin' AND a.admin_option AND NOT a.inherit_option AND NOT a.set_option), false)
          FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
          JOIN pg_roles g ON g.oid = a.grantor
         WHERE r.rolname = 'bri_customer_admin_api' OR m.rolname = 'bri_customer_admin_api') AS provider_edge_only" \
    -c 'ROLLBACK'
}

# Binding qualification gate: the newest PASS log for REV containing every DEMO-14 A5 check.
qualified() {
  local f
  for f in $(ls -1t "$HANDOVER"/demo12-qualification-*.log 2>/dev/null); do
    grep -qx "== DEMO-12 qualification PASSED for $REV" "$f" || continue
    for line in 'PASS Supabase provider objects simulated' 'PASS provider views unreadable' \
                'PASS corrected readback still rejects 8' 'PASS A5 reproduced' 'PASS preflight forecast' \
                'PASS continuation from "0003 committed"' 'PASS binding prefix: PostgreSQL 17'; do
      grep -q "^$line" "$f" || return 1
    done
    log "binding qualification of $REV: $(basename "$f")"; return 0
  done
  return 1
}

case "$phase" in
resume)
  need login
  qualified || stop "no binding qualification PASS log for $REV with the A5 checks in $HANDOVER"
  for p in check preflight install-core install-insight verify; do
    if [ -f "$STATE/$p.ok" ] && [ "$p" != check ] && [ "$p" != preflight ] && [ "$p" != verify ]; then log "$p already complete"; continue; fi
    "$0" "$p" || stop "phase $p failed; nothing further runs"
  done
  log "PHASE A DATABASE COMMISSIONING COMPLETE"; exit 0 ;;
check)
  log "revision $REV, owner service $OWNER, migrator service $MIGRATOR"
  env -i LD_LIBRARY_PATH="$PGLIB" "$PGBIN/pg_dump" --version | grep -q ' 17\.' || stop "PostgreSQL 17 tools missing"
  "$PY" scripts/demo13/customer_admin_install.py package > "$STATE/package.json"
  "$PY" - "$STATE/package.json" "$IAM_DIGEST" "$CORE_DIGEST" "$INSIGHT_DIGEST" "$AUTHORITY_DIGEST" "$ONBOARDING_DIGEST" "$COMMUNICATIONS_DIGEST" "$WORKSPACE_DIGEST" "$COMMERCIAL_DIGEST" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1]))
got = (d['accepted_iam_manifest'], d['core']['sha256'], d['insight_0009']['sha256'], d['platform_authority_0010']['sha256'],
       d['customer_onboarding_0011']['sha256'], d['customer_communications_0012']['sha256'], d['customer_workspace_0013']['sha256'],
       d['commercial_integration_0014']['sha256'])
assert got == tuple(sys.argv[2:10]), got
print('package digests verified: IAM', got[0][:12], 'core', got[1][:12], '0009', got[2][:12], '0010', got[3][:12], '0011', got[4][:12],
      '0012', got[5][:12], '0013', got[6][:12], '0014', got[7][:12])
PY
  complete ;;
baseline)
  need check
  [ ! -e "$STATE/backup" ] || stop "$STATE/backup already exists; review it, do not overwrite"
  # ops requires an interactive terminal, so its own output is not piped; success is logged below.
  "$PY" -B scripts/demo05/operations.py backup --service-file "$SVC" --service "$OWNER" --pg-bin "$PGBIN" --out "$STATE/backup"
  log "application backup written (private)"
  "$PY" -B scripts/demo05/operations.py rehearse-recovery --backup "$STATE/backup" --pg-bin "$PGBIN"
  log "isolated recovery rehearsal completed"
  "$PY" -m scripts.demo09.verify_recovery_evidence "$STATE/backup" | tee -a "$LOG"
  chmod -R go-rwx "$STATE"
  complete ;;
login)
  need baseline
  [ ! -e "$STATE/login.out" ] || stop "an earlier login attempt exists; run reconcile-login (read-only) instead of repeating it"
  cat > "$STATE/login.sql" <<'SQL'
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL password_encryption = 'scram-sha-256';
CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password bri_customer_admin_api
SELECT coalesce(bool_and(rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
       AND NOT rolreplication AND NOT rolbypassrls), false) AS flags_ok
  FROM pg_roles WHERE rolname = 'bri_customer_admin_api' \gset
SELECT count(*) = 1 AND coalesce(bool_and(r.rolname = 'bri_customer_admin_api' AND m.rolname = 'postgres'
       AND g.rolname = 'supabase_admin' AND a.admin_option AND NOT a.inherit_option AND NOT a.set_option), false) AS edge_ok
  FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
  JOIN pg_roles g ON g.oid = a.grantor
 WHERE r.rolname = 'bri_customer_admin_api' OR m.rolname = 'bri_customer_admin_api' \gset
\echo readback flags_ok=:flags_ok provider_edge_only=:edge_ok
\prompt 'Type COMMIT to keep the role (anything else rolls back): ' decision
\echo
SELECT :'decision' = 'COMMIT' AND :'flags_ok'::boolean AND :'edge_ok'::boolean AS do_commit \gset
\if :do_commit
COMMIT;
\echo BRI_LOGIN_OUTCOME=COMMITTED
\else
ROLLBACK;
\echo BRI_LOGIN_OUTCOME=ROLLED_BACK
\endif
SQL
  env -i HOME="$HOME" PATH=/usr/bin:/bin LD_LIBRARY_PATH="$PGLIB" PGSERVICEFILE="$SVC" \
    "$PGBIN/psql" "service=$OWNER" -X -q -f "$STATE/login.sql" | tee "$STATE/login.out" | tee -a "$LOG"
  # The marker must be on its own line AND the committed role must read back correctly from the database.
  grep -qx 'BRI_LOGIN_OUTCOME=COMMITTED' "$STATE/login.out" || stop "restricted login not committed; run reconcile-login (read-only) before anything else"
  [ "$(role_readback)" = 't|t|t' ] || stop "role readback after commit does not match; review before any retry"
  log "role readback: exists, attributes and provider-only membership verified"
  complete ;;
reconcile-login)
  [ ! -f "$STATE/login.ok" ] || stop "login phase already completed"
  # For an earlier login phase whose transaction committed but whose outcome was misread
  # (DEMO-14: prompt and marker on one line). Read-only: never creates, alters or drops the role.
  need baseline
  [ -f "$STATE/login.out" ] || stop "no earlier login attempt recorded"
  grep -qE '(^|: )(ROLE COMMITTED|BRI_LOGIN_OUTCOME=COMMITTED)$' "$STATE/login.out" \
    || stop "the earlier login attempt did not commit; do not reconcile"
  readback=$(role_readback)
  log "role readback (exists|attributes|provider-only membership): $readback"
  [ "$readback" = 't|t|t' ] || stop "role state does not match the qualified requirements; review"
  : > "$STATE/login.ok"; log "login phase reconciled from database evidence (no change made)"
  exit 0 ;;
preflight)
  need login
  installer preflight | tee "$STATE/preflight.out" | tee -a "$LOG"
  last_json "$STATE/preflight.out" > "$STATE/preflight.json"
  "$PY" - "$STATE/preflight.json" <<'PY' | tee -a "$LOG"
import json, sys
r = json.load(open(sys.argv[1]))
print('plan:', r['plan']); print('existing tenants:', ', '.join(r['existing_tenants']) or 'none')
for t, label in (('tenant-synth-noordlicht', 'Noordlicht'), ('tenant-brs', 'Black Raven Studios')):
    print(f'{label}:', 'EXISTS - do not create' if t in r['existing_tenants'] else 'absent')
assert r['plan'] in ('iam-0003-0004 + core', 'iam-0004 + core', 'core'), r['plan']
for m in r['runtime_prerequisites_missing']:
    print('RUNTIME PREREQUISITE MISSING (verify will fail until provided):', m)
PY
  complete ;;
install-core)
  need preflight
  qualified || stop "no binding qualification PASS log for $REV with the A5 checks in $HANDOVER"
  # Keep the evidence of the A5 attempt (0003 committed, 0004 rolled back); never overwrite it.
  if [ -f "$STATE/install-core.out" ] && [ ! -e "$STATE/install-core.a5.out" ]; then
    mv "$STATE/install-core.out" "$STATE/install-core.a5.out"; log "earlier install-core output kept as install-core.a5.out"
  fi
  installer install --approve-install "$CORE_DIGEST" | tee "$STATE/install-core.out" | tee -a "$LOG"
  grep -q '"core already installed"' <(installer preflight) || stop "core state not confirmed after installation"
  complete ;;
install-insight)
  need install-core
  qualified || stop "no binding qualification PASS log for $REV with the A5 checks in $HANDOVER"
  installer install-insight --approve-install "$INSIGHT_DIGEST" | tee "$STATE/install-insight.out" | tee -a "$LOG"
  complete ;;
install-authority)
  # Release 1 permanent correction (DB-3). Requires the database at core + 0009 (Phase A complete) and a
  # binding qualification PASS log for REV that includes the end-to-end customer workflow.
  rm -f "$STATE/check.ok"; "$0" check || stop "package check failed"
  qualified || stop "no binding qualification PASS log for $REV in $HANDOVER"
  grep -q '^Customer administration end-to-end workflow passed' "$(ls -1t "$HANDOVER"/demo12-qualification-*.log | head -1)" \
    || stop "the newest binding log lacks the end-to-end customer workflow"
  installer install-authority --approve-install "$AUTHORITY_DIGEST" | tee "$STATE/install-authority.out" | tee -a "$LOG"
  grep -q '^Installed\.' "$STATE/install-authority.out" || stop "0010 not installed (see output); nothing further runs"
  rm -f "$STATE/verify.ok"; "$0" verify || stop "verification after 0010 failed"
  complete ;;
install-releases)
  # One run for the authorised Release 1 and Release 2 changes: 0010 (DB-3) unless already installed, then 0011 (DB-4).
  if [ -f "$STATE/install-authority.ok" ]; then log "0010 already installed"; else "$0" install-authority || stop "0010 failed; nothing further runs"; fi
  "$0" install-onboarding || stop "0011 failed"
  log "RELEASE 1 AND 2 DATABASE CHANGES INSTALLED"; exit 0 ;;
install-communications)
  # Release 2 completion (DB-5): onboarding communications and the platform audit history. Requires 0011 installed and a
  # binding qualification PASS log for REV with the complete Release 2 workflow (R2-7 to R2-9).
  rm -f "$STATE/check.ok"; "$0" check || stop "package check failed"
  qualified || stop "no binding qualification PASS log for $REV in $HANDOVER"
  grep -q '^PASS R2-9\.' "$(ls -1t "$HANDOVER"/demo12-qualification-*.log | head -1)" \
    || stop "the newest binding log lacks the Release 2 communications and audit workflow"
  installer install-communications --approve-install "$COMMUNICATIONS_DIGEST" | tee "$STATE/install-communications.out" | tee -a "$LOG"
  grep -q '^Installed\.' "$STATE/install-communications.out" || stop "0012 not installed (see output); nothing further runs"
  rm -f "$STATE/verify.ok"; "$0" verify || stop "verification after 0012 failed"
  complete ;;
install-workspace)
  # Release 4 (DB-6): customer modules, customer administration and the knowledge library. Requires 0012 installed and a
  # binding qualification PASS log for REV with the Release 4 workflow (R4-1 to R4-9). Deploy the API and website first;
  # every Release 4 switch stays off until this phase has completed.
  rm -f "$STATE/check.ok"; "$0" check || stop "package check failed"
  qualified || stop "no binding qualification PASS log for $REV in $HANDOVER"
  grep -q '^PASS R4-9\.' "$(ls -1t "$HANDOVER"/demo12-qualification-*.log | head -1)" \
    || stop "the newest binding log lacks the Release 4 workflow"
  installer install-workspace --approve-install "$WORKSPACE_DIGEST" | tee "$STATE/install-workspace.out" | tee -a "$LOG"
  grep -q '^Installed\.' "$STATE/install-workspace.out" || stop "0013 not installed (see output); nothing further runs"
  rm -f "$STATE/verify.ok"; "$0" verify || stop "verification after 0013 failed"
  complete ;;
install-commercial)
  # Stage B (DB-7): customer suspension and the BRS commercial integration. Requires 0013 installed and a binding
  # qualification PASS log for REV with the R5 checks. Every Stage B switch stays off until this phase has completed.
  rm -f "$STATE/check.ok"; "$0" check || stop "package check failed"
  qualified || stop "no binding qualification PASS log for $REV in $HANDOVER"
  grep -q '^PASS R5-2\.' "$(ls -1t "$HANDOVER"/demo12-qualification-*.log | head -1)" \
    || stop "the newest binding log lacks the Stage B workflow"
  installer install-commercial --approve-install "$COMMERCIAL_DIGEST" | tee "$STATE/install-commercial.out" | tee -a "$LOG"
  grep -q '^Installed\.' "$STATE/install-commercial.out" || stop "0014 not installed (see output); nothing further runs"
  rm -f "$STATE/verify.ok"; "$0" verify || stop "verification after 0014 failed"
  complete ;;
install-onboarding)
  # Release 2 (DB-4). Requires 0010 installed and a binding qualification PASS log for REV with the
  # end-to-end workflow including the Release 2 provisioning scenario.
  rm -f "$STATE/check.ok"; "$0" check || stop "package check failed"
  qualified || stop "no binding qualification PASS log for $REV in $HANDOVER"
  grep -q '^PASS R2-6\.' "$(ls -1t "$HANDOVER"/demo12-qualification-*.log | head -1)" \
    || stop "the newest binding log lacks the Release 2 workflow"
  installer install-onboarding --approve-install "$ONBOARDING_DIGEST" | tee "$STATE/install-onboarding.out" | tee -a "$LOG"
  grep -q '^Installed\.' "$STATE/install-onboarding.out" || stop "0011 not installed (see output); nothing further runs"
  rm -f "$STATE/verify.ok"; "$0" verify || stop "verification after 0011 failed"
  complete ;;
verify)
  need install-core
  installer preflight | tee "$STATE/verify.out" | tee -a "$LOG"
  last_json "$STATE/verify.out" > "$STATE/verify.json"
  "$PY" - "$STATE/verify.json" <<'PY' | tee -a "$LOG"
import json, sys
r = json.load(open(sys.argv[1]))
assert r['plan'] == 'core already installed', r['plan']
print('core installed; 0009 installed:', r['state']['0009']); print('state:', r['state'])
missing = r['runtime_prerequisites_missing']
for m in missing:
    print('RUNTIME PREREQUISITE MISSING:', m)
assert not missing, 'runtime prerequisites missing: the customer administration runtime would deny every request'
print('runtime prerequisites: issuer pinned, platform superadmin, governance fence, customer policies - OK')
PY
  complete ;;
esac
