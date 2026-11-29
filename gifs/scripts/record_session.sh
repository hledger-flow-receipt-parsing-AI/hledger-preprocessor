#!/usr/bin/env bash
# =============================================================================
# record_session.sh <SESSION> — record one terminal session end to end.
#
# Everything is derived from scenarios/sessions/<slug>.yaml:
#   1. build the invented finance root (and a fresh home directory)
#   2. record the REAL commands and TUIs under asciinema: the driver types at
#      a real bash prompt and answers what the program shows
#      (gifs/automation/session_driver.py)
#   3. render GIF (agg) + MP4, build the marker sidecar from the cast (steps
#      and DAG nodes, observed, no heuristics) with the fingerprint of the
#      run that was recorded
#
# Usage:  gifs/scripts/record_session.sh categorise
#         UPDATE_GOLDEN=1 gifs/scripts/record_session.sh categorise
#             (the recorded run becomes the golden run record; without it
#              the sidecar only carries the recorded run's fingerprint and
#              test/scenarios/test_sessions.py compares it to the golden)
# =============================================================================
set -euo pipefail

SESSION="${1:?usage: record_session.sh <SESSION>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_ROOT"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

# One theme unless the caller asks for the themed variants (8x agg renders).
export GIF_GENERATE_THEMED="${GIF_GENERATE_THEMED:-false}"
export GIF_GENERATE_SHOWCASE="${GIF_GENERATE_SHOWCASE:-false}"

# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"
# common.sh resets PROJECT_ROOT (init_demo normally fills it in).
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# ── 0. Recording metadata from the manifest ──────────────────────────────────
eval "$(python -m scenarios.harness.session "$SESSION" --info)"
# sets: SESSION_ID SESSION_SLUG DEMO_DIR DEMO_TITLE GIF_VIDEO SESSION_ROWS
#       SESSION_COLS SESSION_BASE TUI_NODE
export SESSION_ID SESSION_BASE

# ── 1. Build the invented finance root ───────────────────────────────────────
python -m scenarios.harness.session "$SESSION_ID" --materialize --base "$SESSION_BASE" >/dev/null
log "Session ${SESSION_ID}: folder at ${SESSION_BASE}"

# ── 2.+3. Record, render, convert (common.sh) ────────────────────────────────
DEMO_NAME="$GIF_VIDEO"
DEMO_DIR_PATH="${PROJECT_ROOT}/gifs/${DEMO_DIR}"
OUTPUT_DIR="${DEMO_DIR_PATH}/output"
RECORDINGS_DIR="${DEMO_DIR_PATH}/recordings"
CAST_FILE="${RECORDINGS_DIR}/${DEMO_NAME}.cast"
OUTPUT_GIF="${OUTPUT_DIR}/${DEMO_NAME}.gif"
SHOWCASE_GIF="${OUTPUT_DIR}/${DEMO_NAME}_showcase.gif"
GIF_CONFIG_FILE="${PROJECT_ROOT}/gifs/gif_config.yaml"
mkdir -p "$OUTPUT_DIR" "$RECORDINGS_DIR"
header "hledger-preprocessor: ${DEMO_NAME} (session ${SESSION_ID})"
run_preflight_checks
load_gif_config "$DEMO_NAME"

# The cast stays exactly as recorded: the legacy clean-up removes lone
# spaces, which here are the spaces of the typed commands.
export SKIP_CAST_POSTPROCESS=1
run_full_pipeline "gifs.automation.session_driver" "$DEMO_TITLE" "$SESSION_ROWS" "$SESSION_COLS"

# ── 3b. Marker sidecar from the cast + fingerprint of the recorded run ───────
# UPDATE_GOLDEN=1: the run that was just recorded becomes the golden record
# (scenarios/_runs/session_<slug>.run.json) instead of being compared to it.
FACTS_ARGS=(--facts-of "$SESSION_BASE")
[[ "${UPDATE_GOLDEN:-0}" == "1" ]] && FACTS_ARGS+=(--update)
if ! RUN_FINGERPRINT="$(python -m scenarios.harness.session "$SESSION_ID" "${FACTS_ARGS[@]}")"; then
    error "The recorded run is not what the manifest expects — no sidecar written."
    exit 1
fi
log "Recorded run fingerprint: ${RUN_FINGERPRINT}"
python -m gifs.automation.markers \
    --cast "$CAST_FILE" --gif "$OUTPUT_GIF" --tui-node "$TUI_NODE" \
    --idle-limit "$DEFAULT_IDLE_TIME_LIMIT" --fingerprint "$RUN_FINGERPRINT" \
    --out "${OUTPUT_DIR}/${DEMO_NAME}_markers.json"

print_summary
log "Done: ${SESSION_ID} -> ${OUTPUT_DIR}/${GIF_VIDEO}.mp4"
