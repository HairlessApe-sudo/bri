#!/usr/bin/env bash
# DEMO-14 Release 1: customer directory 403 — read-only diagnosis, then (only if it shows exactly the missing
# issuer pin and you type PIN) one INSERT of the Supabase Auth issuer into bri.provider_event_source as bri_migrator.
# No secrets are printed. Output: handover/demo14-directory-access.out
set -Eeuo pipefail; umask 077
H=/mnt/c/Users/black/Documents/BRS/BRI/handover; OUT="$H/demo14-directory-access.out"
T=$HOME/.local/share/bri-tools/postgresql17/root/usr
ISSUER='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1'
psqlx() { env -i HOME="$HOME" PATH=/usr/bin:/bin TERM="${TERM:-xterm}" LD_LIBRARY_PATH="$T/lib/x86_64-linux-gnu" \
  PGSERVICEFILE="$HOME/.config/bri/pg_service.conf" "$T/lib/postgresql/17/bin/psql" "service=$1" -X -v ON_ERROR_STOP=1 "${@:2}"; }
diag() {
psqlx bri-demo04-owner -At -F '|' <<'SQL'
SET default_transaction_read_only = on;
SELECT 'identity', session_user, current_setting('server_version');
SELECT 'registry_stats', coalesce(n_live_tup,0) FROM pg_stat_user_tables WHERE relid='bri.provider_event_source'::regclass;
SELECT 'registry', count(*), coalesce(max(issuer),'-') FROM bri.provider_event_source;
SELECT 'superadmin', i.auth_issuer, i.provider_type, i.status, p.status, (p.deletion_requested_at IS NULL),
       (i.auth_subject = i.auth_user_id::text),
       (SELECT count(*) FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL),
       (SELECT count(*) FROM bri.auth_sessions s WHERE s.principal_id=p.principal_id AND s.auth_user_id=i.auth_user_id
          AND s.revoked_at IS NULL AND s.started_at<=clock_timestamp()
          AND clock_timestamp()<least(s.expires_at,s.started_at+interval '8 hours'))
  FROM bri.platform_superadmins g JOIN bri.auth_principals p USING(principal_id)
  JOIN bri.auth_identity_links i USING(principal_id) WHERE g.status='active' ORDER BY 2;
SELECT 'policy', count(*) FROM pg_policies WHERE schemaname='bri' AND tablename='provider_event_source'
  AND policyname='customer_prepare_source' AND cmd='SELECT';
SQL
}
echo "== $(date -u +%FT%TZ) read-only diagnosis" | tee "$OUT"
diag | tee -a "$OUT"
R=$(grep '^registry|' "$OUT" | tail -1)
S=$(grep -c "^superadmin|$ISSUER|native|active|active|t|t|0|[1-9]" "$OUT" || true)
if [ "$R" = "registry|1|$ISSUER" ]; then echo "RESULT: issuer already pinned; cause is elsewhere — send this file to Cloudy" | tee -a "$OUT"; exit 0; fi
if [ "$R" != "registry|0|-" ] || ! grep -qx "registry_stats|0" "$OUT" || [ "$S" -lt 1 ] || ! grep -qx 'policy|1' "$OUT"; then
  echo "RESULT: not the expected state (no change made) — send this file to Cloudy" | tee -a "$OUT"; exit 0; fi
echo "RESULT: issuer registry is empty; every other directory condition holds for an active platform superadmin" | tee -a "$OUT"
read -r -p "Type PIN to bind the issuer $ISSUER (anything else: stop, nothing changed): " A
[ "$A" = PIN ] || { echo "stopped by owner; nothing changed" | tee -a "$OUT"; exit 0; }
psqlx bri-demo05-migrator -q <<SQL | tee -a "$OUT"
BEGIN;
SELECT session_user = 'bri_migrator' AS ok \gset
\if :ok
\else
  \echo 'STOP: unexpected migrator identity'
  ROLLBACK;
  \quit
\endif
SET LOCAL statement_timeout = '10s';
INSERT INTO bri.provider_event_source(issuer) VALUES ('$ISSUER');
COMMIT;
\echo 'BRI_ISSUER_PIN=COMMITTED'
SQL
echo "== readback" | tee -a "$OUT"; diag | grep '^registry' | tee -a "$OUT"
grep -qx "registry|1|$ISSUER" "$OUT" && echo "RESULT: issuer pinned and verified — reload the Customers page" | tee -a "$OUT"
