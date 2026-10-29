#!/usr/bin/env bash
# =============================================================================
# record_scenario.sh <SCENARIO_ID> — record one user-story demo end to end.
#
# Everything is derived from scenarios/<id>.yaml:
#   1. materialise the real fixtures into a fresh finance root
#   2. record the REAL `hledger_preprocessor --tui-label-receipts` run under
#      asciinema (the driver answers whatever question the TUI focuses)
#   3. render GIF (agg) + MP4, build the marker sidecar from the cast
#      (gifs/automation/markers.py — observed focus markers, no heuristics)
#   4. render the typed INPUT segments (config / categories / opening journal /
#      bank CSV) from the files the run actually used
#   5. stitch the full-path video per recording.stitch and verify durations
#
# Usage:  gifs/scripts/record_scenario.sh US-2b.3
#         SKIP_STITCH=1 gifs/scripts/record_scenario.sh US-2b.3
# =============================================================================
set -euo pipefail

SCENARIO_ID="${1:?usage: record_scenario.sh <SCENARIO_ID>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_ROOT"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

# One theme unless the caller asks for the themed variants (8x agg renders).
export GIF_GENERATE_THEMED="${GIF_GENERATE_THEMED:-false}"
export GIF_GENERATE_SHOWCASE="${GIF_GENERATE_SHOWCASE:-false}"

# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"
# common.sh resets PROJECT_ROOT (init_demo normally fills it in); we are not
# a demo-dir generate.sh, so restore it before building any path from it.
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# ── 0. Recording metadata from the manifest ──────────────────────────────────
eval "$(python -m scenarios.harness.recording_info "$SCENARIO_ID")"
# sets: SCENARIO_SLUG DEMO_DIR DEMO_TITLE TUI_NODE GIF_VIDEO STITCH

# ── 1. Materialise the fixtures ──────────────────────────────────────────────
SCENARIO_ROOT="$(python -c 'import tempfile,sys; print(tempfile.gettempdir())')/hledger_scenario_${SCENARIO_SLUG}"
CONFIG_FILEPATH="$(python -m scenarios.harness.materialize "$SCENARIO_ID" --base-dir "$SCENARIO_ROOT")"
export CONFIG_FILEPATH SCENARIO_ID
log "Scenario ${SCENARIO_ID}: fixtures at ${SCENARIO_ROOT}"

# ── 2.+3. Record, render, convert (common.sh) ────────────────────────────────
# init_demo expects the demo dir's generate.sh as caller; emulate its state.
DEMO_NAME="$DEMO_DIR"
DEMO_DIR_PATH="${PROJECT_ROOT}/gifs/${DEMO_DIR}"
OUTPUT_DIR="${DEMO_DIR_PATH}/output"
RECORDINGS_DIR="${DEMO_DIR_PATH}/recordings"
CAST_FILE="${RECORDINGS_DIR}/${DEMO_NAME}.cast"
OUTPUT_GIF="${OUTPUT_DIR}/${DEMO_NAME}.gif"
SHOWCASE_GIF="${OUTPUT_DIR}/${DEMO_NAME}_showcase.gif"
GIF_CONFIG_FILE="${PROJECT_ROOT}/gifs/gif_config.yaml"
mkdir -p "$OUTPUT_DIR" "$RECORDINGS_DIR"
header "hledger-preprocessor: ${DEMO_NAME} (${SCENARIO_ID})"
run_preflight_checks
load_gif_config "$DEMO_NAME"

run_full_pipeline "gifs.automation.receipt_editor" "$DEMO_TITLE" 50 120

# ── 3b. Marker sidecar from the cast + fingerprint of the recorded run ───────
LABEL_JSON="$(find "${SCENARIO_ROOT}/receipt_labels" -name '*.json' | head -1)"
if [[ -z "$LABEL_JSON" ]]; then
    error "The recorded run produced no label JSON — refusing to build a sidecar."
    exit 1
fi
RUN_FINGERPRINT="$(python -m scenarios.harness.run_scenario "$SCENARIO_ID" --fingerprint-of "$LABEL_JSON" --base-dir "$SCENARIO_ROOT")"
log "Recorded run fingerprint: ${RUN_FINGERPRINT}"
python -m gifs.automation.markers \
    --cast "$CAST_FILE" --gif "$OUTPUT_GIF" --tui-node "$TUI_NODE" \
    --idle-limit "$DEFAULT_IDLE_TIME_LIMIT" --fingerprint "$RUN_FINGERPRINT" \
    --out "${OUTPUT_DIR}/${DEMO_NAME}_markers.json"

# ── 4. Typed input segments from the materialised fixtures ───────────────────
python -m gifs.automation.typed_segments --scenario "$SCENARIO_ID" \
    --root "$SCENARIO_ROOT" --out "$OUTPUT_DIR"

# ── 5. Stitch the full-path video ────────────────────────────────────────────
if [[ "${SKIP_STITCH:-0}" == "1" ]]; then
    log "Skipping stitch (SKIP_STITCH=1)"
else
    python -m gifs.automation.stitch_full_path --scenario "$SCENARIO_ID" \
        --tui-mp4 "${OUTPUT_DIR}/${DEMO_NAME}.mp4" \
        --output "${OUTPUT_DIR}/${GIF_VIDEO}.mp4"
fi

print_summary
log "Done: ${SCENARIO_ID} -> ${OUTPUT_DIR}/${GIF_VIDEO}.mp4"
