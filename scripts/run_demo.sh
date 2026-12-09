#!/usr/bin/env bash
# OneMemory demo runner.
#
# Runs the two-session demo on fresh copies of demo/:
#   session 1 (learn):  the agent gets the 5 project rules in its prompt,
#                       implements the task, and stores the rules + its
#                       decisions in Meko.
#   session 2 (recall): a FRESH copy of demo/ (no session-1 code), a fresh
#                       process, and NO rules in the prompt. The agent must
#                       recall the rules from Meko and implement the same task.
#
# The agent CLI copies the pristine demo/ project into each session's
# workdir itself (--project is the source, --workdir the fresh copy), so
# the checked-in demo/ stays pristine. After session 1, this script reads
# the learn session's decision-log content hash from its report and
# passes it to session 2 (--learn-artifact-hash), so session 2 can fetch
# session 1's decision log with artifact_get.
#
# Environment (set before running):
#   MEKO_HELPER   Path to a Meko MCP client helper (client.py). The agent
#                 uses it in subprocess mode; the helper holds the Meko
#                 credential, so no API key is ever passed here.
#                 (Alternative: MEKO_API_KEY for direct HTTP mode.)
#   LLM_COMMAND   Command the agent shells out to for LLM calls, e.g.
#                 "python3 scripts/llm_via_seek.py". If unset, the agent
#                 uses direct HTTP mode (LLM_BASE_URL / LLM_API_KEY /
#                 LLM_MODEL).
#
# No secrets in this script. No API keys, no tokens.
#
# Usage:
#   bash scripts/run_demo.sh [output-dir]
# Output goes to <output-dir> (default: ./demo-output):
#   session1/  copy of demo/ after the learn session (+ report-learn.json)
#   session2/  copy of demo/ after the recall session (+ report-recall.json)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${1:-$REPO_ROOT/demo-output}"
DATAPACK="7b383175-4aa8-4678-886e-56dd18b006bc"

if ! python3 -m pytest --version >/dev/null 2>&1; then
    echo "ERROR: pytest is not installed for python3." >&2
    echo "The agent loop runs pytest on the demo project; install it first, e.g.:" >&2
    echo "  python3 -m pip install pytest" >&2
    exit 2
fi

mkdir -p "$OUT_DIR"

echo "== OneMemory demo =="
echo "repo:     $REPO_ROOT"
echo "output:   $OUT_DIR"
echo "datapack: $DATAPACK"
echo

run_session() {
    local mode="$1"
    local copy="$2"
    local report="$3"
    local extra_args=()
    if [ "$mode" = "recall" ]; then
        # Content hash of session 1's decision log, for artifact_get.
        local hash
        hash="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('artifact', {}).get('content_hash') or '')" "$OUT_DIR/session1/report-learn.json" 2>/dev/null || true)"
        if [ -n "$hash" ]; then
            extra_args=(--learn-artifact-hash "$hash")
            echo "(passing learn artifact hash to recall session)"
        else
            echo "(warning: no learn artifact hash found; recall session will skip artifact_get)"
        fi
    fi
    echo "== session: $mode (workdir: $copy) =="
    (cd "$REPO_ROOT" && python3 -m onememory.cli run \
        --task-file demo/TASK.md \
        --project demo \
        --mode "$mode" \
        --datapack "$DATAPACK" \
        --workdir "$copy" \
        --report "$report" \
        "${extra_args[@]}")
    echo
}

run_session learn  "$OUT_DIR/session1" "$OUT_DIR/session1/report-learn.json"
run_session recall "$OUT_DIR/session2" "$OUT_DIR/session2/report-recall.json"

echo "== done =="
echo "session 1 report: $OUT_DIR/session1/report-learn.json"
echo "session 2 report: $OUT_DIR/session2/report-recall.json"
echo "Run 'python3 verify/verify.py' to check both sessions."
