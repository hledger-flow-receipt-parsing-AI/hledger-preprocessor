#!/usr/bin/env bash
# =============================================================================
# Regenerate scenario golden run records + the derived DAG overlay from REAL
# scenario runs.  Run this after changing code or a manifest's fixtures/answers
# so the golden snapshots, the DAG node content and (on next recording) the GIF
# all reflect the new real behaviour.
#
#   scenarios/regenerate.sh                # all scenarios and sessions
#   scenarios/regenerate.sh US-2b.1        # one labelling scenario
#   scenarios/regenerate.sh tag_backlog    # one terminal session
#
# Requires the runnable stack: the hledger_preprocessor conda env active (or its
# python on PATH), hledger + hledger-flow on PATH, and tui_labeller + pexpect
# installed.  Each scenario spawns the real TUI (~1 min).
# =============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

export MPLBACKEND="${MPLBACKEND:-Agg}"
export HLEDGER_PREPROCESSOR_HEADLESS=1
export PATH="$HOME/.local/bin:$PATH"

scenarios=("$@")
if [ ${#scenarios[@]} -eq 0 ]; then
    mapfile -t scenarios < <(
        python3 -c "from scenarios.harness.manifest import all_manifests; \
from scenarios.harness.session import all_sessions; \
print('\n'.join([m.id for m in all_manifests()] + [s.id for s in all_sessions()]))"
    )
fi

for s in "${scenarios[@]}"; do
    if python3 -c "import sys; from scenarios.harness.session import load_session; load_session(sys.argv[1])" "$s" 2>/dev/null; then
        echo ">>> Running terminal session $s ..."
        python3 -m scenarios.harness.session "$s" --update
    else
        echo ">>> Running scenario $s ..."
        python3 -m scenarios.harness.run_scenario "$s" --update
    fi
done

echo ">>> Deriving DAG overlay ..."
python3 -m scenarios.harness.derive_dag

echo "Done. Review + commit scenarios/_runs/*.run.json and"
echo "user_stories/dag/userstory_dag_derived.yaml"
