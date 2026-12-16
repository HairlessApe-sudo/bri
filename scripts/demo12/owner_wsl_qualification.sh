#!/usr/bin/env bash
# DEMO-12/14 binding qualification, one command, run by the Owner in WSL.
# Run with a clean environment (env -i, see docs/demo14-operational-enablement.md) so no PG* setting is inherited;
# pass BRI_QUALIFY_PYTHON through env -i when the system python3 lacks venv/ensurepip.
# Why WSL: the accepted PostgreSQL 17 tooling (~/.local/share/bri-tools), the AM7 supplemental
# migrations (~/.local/share/bri-dev-02-am15/db/identity_changes) and the private recovery
# evidence (~/.local/state/bri-demo09-recovery-*) exist only there.
# Local only: disposable PG17 clusters, no DSN, no network, no hosted access. The evidence is
# only read. The full log is written next to the repository on Windows so Claude can read it.
#
#   REV=<revision>  bash scripts/demo12/owner_wsl_qualification.sh   (from any directory)
set -euo pipefail
REPO=/mnt/c/Users/black/Documents/BRS/BRI
REV="${REV:?set REV to the revision to qualify}"
EVIDENCE="${EVIDENCE:-$HOME/.local/state/bri-demo09-recovery-20261210T111618Z}"
WT="$HOME/.local/share/bri-demo08/demo12-qualification"
OUT="$REPO/handover"; mkdir -p "$OUT"
LOG="$OUT/demo12-qualification-$(date -u +%Y%m%dT%H%M%SZ).log"
exec > >(tee "$LOG") 2>&1
echo "== DEMO-12 binding qualification of $REV ($(date -u +%FT%TZ))"
cd "$REPO"
git fetch --quiet origin
git cat-file -e "$REV^{commit}"
if [ -d "$WT" ]; then git -C "$WT" checkout --quiet --detach "$REV"; else git worktree add --quiet --detach "$WT" "$REV"; fi
cd "$WT"
test -z "$(git status --porcelain)" || { echo 'worktree not clean'; exit 1; }
echo "worktree $(git rev-parse HEAD)"
LD_LIBRARY_PATH="$HOME/.local/share/bri-tools/postgresql17/root/usr/lib/x86_64-linux-gnu" "$HOME/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin/postgres" --version
for f in 0044_account_bootstrap 0045_am7_admin_lifecycle 0046_account_mfa_reset 0047_platform_workspace_status; do
  sha256sum "$HOME/.local/share/bri-dev-02-am15/db/identity_changes/$f.sql"; done
sha256sum db/iam_changes/000[3-9]*.sql db/iam_changes/001[0-9]*.sql db/ai_changes/*.sql
# Environment preparation: always fresh, never reused, and nothing database-related runs unless
# every step succeeds (DEMO-14 tooling defect: a failed venv used to fall through).
BASE_PY="${BRI_QUALIFY_PYTHON:-python3}"
prepare_environment() {
  "$BASE_PY" -m venv --clear .venv || return 1
  .venv/bin/python -m pip --version >/dev/null || return 1
  .venv/bin/python -m pip install -q --require-virtualenv -r requirements.txt || return 1
  .venv/bin/python - <<'PY' || return 1
import importlib.metadata as m, pathlib, re
for line in pathlib.Path('requirements.txt').read_text().split():
    name, version = re.fullmatch(r'([A-Za-z0-9_.-]+)(?:\[[^]]*\])?==([^\s]+)', line).groups()
    assert m.version(name) == version, (name, m.version(name), version)
import httpx, psycopg, psycopg_pool, fastapi  # noqa: F401
print('environment ok:', len(pathlib.Path('requirements.txt').read_text().split()), 'pinned packages')
PY
}
if ! prepare_environment; then
  rm -rf .venv
  echo 'STOP: Python environment preparation failed; no qualification step was run.'
  echo 'Set BRI_QUALIFY_PYTHON to an interpreter with venv and pip (e.g. the standalone Python 3.14.9).'
  exit 1
fi
export PYTHONPATH=.:src:tests
echo '== A: recovery evidence, IAM manifest, 0005-0008 lifecycle, pooled runtime (accepted package)'
PYTHON=.venv/bin/python bash scripts/demo09/owner_qualification.sh "$EVIDENCE"
echo '== B: 0009 platform customer insight on PG17 (separate extension)'
BRI_QUALIFY_AM7=1 .venv/bin/python -m tests.demo11_platform_insight_pg
echo '== C: AI Gateway controls (db/ai_changes/0001) on PG17 (separate extension)'
BRI_QUALIFY_AM7=1 .venv/bin/python -m tests.demo14_ai_controls_pg
echo '== D: 0010-0013 platform authority, customer administration and customer workspace, end to end on PG17'
BRI_QUALIFY_AM7=1 .venv/bin/python -m tests.demo14_customer_workflow_pg
echo "== DEMO-12 qualification PASSED for $(git rev-parse HEAD)"
echo "log: $LOG"
