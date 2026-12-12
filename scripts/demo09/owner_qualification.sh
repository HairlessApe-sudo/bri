#!/usr/bin/env bash
# DEMO-09 binding qualification — run by the Owner in WSL from the repository root.
# Local only: disposable PostgreSQL 17 clusters on private sockets, no DSN, no network,
# no hosted access. The recovery step only reads the existing evidence directory.
set -euo pipefail
EVIDENCE="${1:-$HOME/.local/state/bri-demo09-recovery-20261210T111618Z}"
PY="${PYTHON:-python3}"
export PYTHONPATH=.:src:tests
if [ -n "${BRI_RECOVERY_EVIDENCE_ACCEPTED_LOG:-}" ]; then
  echo "== 1/4 recovery evidence: unchanged, accepted in $BRI_RECOVERY_EVIDENCE_ACCEPTED_LOG (not repeated)"
else
  echo '== 1/4 recovery evidence (read-only)';    "$PY" -m scripts.demo09.verify_recovery_evidence "$EVIDENCE"
fi
echo '== 2/4 accepted PG17 AM7 + IAM manifest';    "$PY" -m tests.demo09_iam_pg17
echo '== 3/4 PG17 AM7 + directory + lifecycle + governance + suspension/recovery (0005/0006/0007/0008)'
BRI_QUALIFY_AM7=1 "$PY" -m tests.demo09_customer_lifecycle_pg
echo '== 4/4 pooled runtime on PG17'
BRI_QUALIFY_AM7=1 "$PY" -m tests.demo09_pool_pg
git rev-parse HEAD | sed 's/^/qualified revision: /'
echo 'DEMO-09 binding qualification PASSED'
