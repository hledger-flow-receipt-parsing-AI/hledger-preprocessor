#!/usr/bin/env bash
# =============================================================================
# Common utilities for GIF generation scripts
# Source this file from individual demo scripts
#
# Usage in demo scripts:
#   SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#   source "${SCRIPT_DIR}/../scripts/common.sh"
#
#   # Then call: init_demo "demo_name" "$@"
# =============================================================================

# Don't set -e here, let the sourcing script decide
set -uo pipefail

# ================================ Colors =====================================
RED="$(tput setaf 1 2>/dev/null || echo '')"
GREEN="$(tput setaf 2 2>/dev/null || echo '')"
YELLOW="$(tput setaf 3 2>/dev/null || echo '')"
BLUE="$(tput setaf 4 2>/dev/null || echo '')"
PURPLE="$(tput setaf 5 2>/dev/null || echo '')"
CYAN="$(tput setaf 6 2>/dev/null || echo '')"
BOLD="$(tput bold 2>/dev/null || echo '')"
RESET="$(tput sgr0 2>/dev/null || echo '')"

# ================================ Logging ====================================
log()    { echo -e "${BOLD}${GREEN}[+]${RESET} $*" ; }
warn()   { echo -e "${BOLD}${YELLOW}[!]${RESET} $*" ; }
error()  { echo -e "${BOLD}${RED}[✗]${RESET} $*" ; }
header() { echo -e "${PURPLE}${BOLD}=== $1 ===${RESET}" ; }
debug()  { [[ "${DEBUG:-0}" == "1" ]] && echo -e "${CYAN}[D]${RESET} $*" || true ; }

# ================================ Config File ================================
# Path to gif_config.yaml (set after SCRIPTS_DIR is determined)
GIF_CONFIG_FILE=""

# Helper to query config using Python
query_config() {
    python -m gifs.automation.gif_config "$@"
}

# ================================ Themes =====================================
# Format: "name:theme_value"
# Built-in themes: asciinema, dracula, monokai, solarized-dark, solarized-light
# Custom themes: comma-separated hex colors (bg,fg,black,red,green,yellow,blue,magenta,cyan,white)
# These are the fallback defaults; config file overrides them
declare -a DEFAULT_THEMES=(
    "dracula:dracula"
    "monokai:monokai"
    "solarized-dark:solarized-dark"
    "solarized-light:solarized-light"
    "amber:0a0a0a,ffb000,1a1a1a,cc4400,ff8800,ffb000,ff6600,cc6600,ffcc00,ffdd88"
    "green-phosphor:0a0a0a,33ff33,1a1a1a,00cc00,33ff33,66ff66,00aa00,009900,99ff99,ccffcc"
    "cyan-cool:0a0f14,00ffff,0a1a1f,ff6666,66ffcc,ffff66,6699ff,ff66ff,00ffff,ffffff"
    "matrix:000000,00ff00,0a0a0a,ff0000,00ff00,ffff00,0066ff,ff00ff,00ffff,ffffff"
)

# ================================ Defaults ===================================
# These can be overridden by gif_config.yaml
DEFAULT_ROWS=50
DEFAULT_COLS=120
DEFAULT_IDLE_TIME_LIMIT=2
DEFAULT_FONT_SIZE=20
DEFAULT_LINE_HEIGHT=1.2

# Config-driven settings (populated by load_gif_config)
GENERATE_THEMED_GIFS="true"
GENERATE_SHOWCASE="true"
CONFIG_DEFAULT_THEME="dracula"
OUTPUT_OPTIMIZE="true"
OUTPUT_CLEAN_BEFORE_GENERATE="true"

# ================================ Global State ===============================
# These are set by init_demo and used throughout
DEMO_NAME=""
DEMO_DIR=""
OUTPUT_DIR=""
RECORDINGS_DIR=""
CAST_FILE=""
OUTPUT_GIF=""
SHOWCASE_GIF=""
PROJECT_ROOT=""

# Array to track generated GIFs (populated by generate_themed_gifs)
declare -a GENERATED_GIFS=()

# ================================ Config Loading =============================

load_gif_config() {
    # Load configuration from gif_config.yaml
    # Usage: load_gif_config [demo_name]
    # If demo_name is provided, also loads demo-specific settings

    local demo_name="${1:-}"

    if [[ ! -f "$GIF_CONFIG_FILE" ]]; then
        debug "No gif_config.yaml found, using defaults"
        return 0
    fi

    log "Loading config from gif_config.yaml..."

    # Ensure PYTHONPATH includes project root for module imports
    export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH:-}"

    # Load global rendering settings
    DEFAULT_FONT_SIZE=$(query_config -c "$GIF_CONFIG_FILE" "rendering.font_size" 2>/dev/null || echo "$DEFAULT_FONT_SIZE")
    DEFAULT_LINE_HEIGHT=$(query_config -c "$GIF_CONFIG_FILE" "rendering.line_height" 2>/dev/null || echo "$DEFAULT_LINE_HEIGHT")
    DEFAULT_ROWS=$(query_config -c "$GIF_CONFIG_FILE" "rendering.terminal.rows" 2>/dev/null || echo "$DEFAULT_ROWS")
    DEFAULT_COLS=$(query_config -c "$GIF_CONFIG_FILE" "rendering.terminal.cols" 2>/dev/null || echo "$DEFAULT_COLS")
    DEFAULT_IDLE_TIME_LIMIT=$(query_config -c "$GIF_CONFIG_FILE" "rendering.idle_time_limit" 2>/dev/null || echo "$DEFAULT_IDLE_TIME_LIMIT")

    # Load theme settings
    GENERATE_THEMED_GIFS=$(query_config -c "$GIF_CONFIG_FILE" "themes.generate_themed_gifs" 2>/dev/null || echo "true")
    GENERATE_SHOWCASE=$(query_config -c "$GIF_CONFIG_FILE" "themes.generate_showcase" 2>/dev/null || echo "true")
    CONFIG_DEFAULT_THEME=$(query_config -c "$GIF_CONFIG_FILE" "themes.default_theme" 2>/dev/null || echo "dracula")

    # Load output settings
    OUTPUT_OPTIMIZE=$(query_config -c "$GIF_CONFIG_FILE" "output.optimize" 2>/dev/null || echo "true")
    OUTPUT_CLEAN_BEFORE_GENERATE=$(query_config -c "$GIF_CONFIG_FILE" "output.clean_before_generate" 2>/dev/null || echo "true")

    # Load themes array from config
    local themes_array
    themes_array=$(query_config -c "$GIF_CONFIG_FILE" --themes-array 2>/dev/null || echo "")
    if [[ -n "$themes_array" && "$themes_array" != "()" ]]; then
        eval "DEFAULT_THEMES=$themes_array"
        debug "Loaded ${#DEFAULT_THEMES[@]} themes from config"
    fi

    # Load demo-specific settings if demo_name provided
    if [[ -n "$demo_name" ]]; then
        local demo_rows demo_cols
        demo_rows=$(query_config -c "$GIF_CONFIG_FILE" --demo-rows "$demo_name" 2>/dev/null || echo "")
        demo_cols=$(query_config -c "$GIF_CONFIG_FILE" --demo-cols "$demo_name" 2>/dev/null || echo "")

        if [[ -n "$demo_rows" ]]; then
            DEFAULT_ROWS="$demo_rows"
            debug "Using demo-specific rows: $DEFAULT_ROWS"
        fi
        if [[ -n "$demo_cols" ]]; then
            DEFAULT_COLS="$demo_cols"
            debug "Using demo-specific cols: $DEFAULT_COLS"
        fi
    fi

    # Allow environment variable overrides (useful for testing)
    GENERATE_THEMED_GIFS="${GIF_GENERATE_THEMED:-$GENERATE_THEMED_GIFS}"
    GENERATE_SHOWCASE="${GIF_GENERATE_SHOWCASE:-$GENERATE_SHOWCASE}"
    OUTPUT_OPTIMIZE="${GIF_OUTPUT_OPTIMIZE:-$OUTPUT_OPTIMIZE}"

    debug "Config: font_size=$DEFAULT_FONT_SIZE, rows=$DEFAULT_ROWS, cols=$DEFAULT_COLS"
    debug "Config: generate_themed=$GENERATE_THEMED_GIFS, showcase=$GENERATE_SHOWCASE"
}

is_demo_enabled() {
    # Check if a demo is enabled in config
    # Usage: is_demo_enabled <demo_name>
    # Returns 0 (true) if enabled, 1 (false) if disabled

    local demo_name="$1"

    if [[ ! -f "$GIF_CONFIG_FILE" ]]; then
        return 0  # Enabled by default if no config
    fi

    local enabled
    enabled=$(query_config -c "$GIF_CONFIG_FILE" --demo-enabled "$demo_name" 2>/dev/null || echo "true")
    [[ "$enabled" == "true" ]]
}

# ================================ Pre-flight Checks ==========================

check_python_stack() {
    # Any Python that can import the project stack is fine (conda env, venv,
    # CI).  Checking the conda env NAME made the scripts machine-specific.
    if ! python -c 'import hledger_preprocessor, tui_labeller, pexpect' 2>/dev/null; then
        error "The active python cannot import hledger_preprocessor, tui_labeller and pexpect."
        warn "Run: gifs/scripts/ensure_tools.sh   (or: conda activate hledger_preprocessor)"
        return 1
    fi
    return 0
}

check_gifsicle() {
    # Optional: only GIF optimisation / the themed showcase need it.
    if ! command -v gifsicle >/dev/null 2>&1; then
        warn "gifsicle not found — GIF optimisation and showcase are skipped (sudo apt install gifsicle)."
    fi
    return 0
}

check_asciinema() {
    if ! command -v asciinema >/dev/null 2>&1; then
        error "asciinema not found!"
        warn "Run: gifs/scripts/ensure_tools.sh   (pip install asciinema==2.4.0)"
        return 1
    fi
    return 0
}

# The asciinema/agg renderer binary; accepted as `agg` or `asciinema-agg`.
AGG_CMD=""

check_agg() {
    if command -v agg >/dev/null 2>&1; then
        AGG_CMD="agg"
    elif command -v asciinema-agg >/dev/null 2>&1; then
        AGG_CMD="asciinema-agg"
    else
        error "agg (asciinema GIF renderer) not found!"
        warn "The renderer is the asciinema/agg release binary, NOT the PyPI 'agg'."
        warn "Run: gifs/scripts/ensure_tools.sh   (downloads it to ~/.local/bin)"
        return 1
    fi
    return 0
}

check_ffmpeg() {
    if ! command -v ffmpeg >/dev/null 2>&1; then
        error "ffmpeg not found!"
        warn "Install with: sudo apt install ffmpeg"
        return 1
    fi
    return 0
}

run_preflight_checks() {
    if [[ "${SKIP_PREFLIGHT:-0}" == "1" ]]; then
        debug "Skipping preflight checks (SKIP_PREFLIGHT=1)"
        return 0
    fi
    check_python_stack || exit 1
    check_gifsicle
    check_asciinema || exit 1
    check_agg || exit 1
    check_ffmpeg || exit 1
}

# ================================ Initialization =============================

init_demo() {
    # Initialize demo environment
    # Usage: init_demo "demo_name" "$@"
    #   demo_name: Name of the demo (e.g., "edit_receipt", "label_transactions")
    #   $@: Script arguments (expects config path as first arg)

    local demo_name="$1"
    shift

    # Require config path
    if [[ $# -lt 1 ]]; then
        error "Missing config file path argument."
        echo "Usage: $0 <config_path>"
        exit 1
    fi

    local config_path="$1"
    export CONFIG_FILEPATH="$config_path"

    # Set global variables
    DEMO_NAME="$demo_name"
    DEMO_DIR="$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)"
    PROJECT_ROOT="$(cd "$DEMO_DIR/../.." && pwd)"
    OUTPUT_DIR="${DEMO_DIR}/output"
    RECORDINGS_DIR="${DEMO_DIR}/recordings"
    CAST_FILE="${RECORDINGS_DIR}/${demo_name}.cast"
    OUTPUT_GIF="${OUTPUT_DIR}/${demo_name}.gif"
    SHOWCASE_GIF="${OUTPUT_DIR}/${demo_name}_showcase.gif"

    # Set config file path
    GIF_CONFIG_FILE="${PROJECT_ROOT}/gifs/gif_config.yaml"

    # Ensure directories exist
    mkdir -p "$OUTPUT_DIR" "$RECORDINGS_DIR"

    # Run preflight checks
    header "hledger-preprocessor: ${demo_name} demo"
    run_preflight_checks

    # Load configuration (including demo-specific settings)
    load_gif_config "$demo_name"

    # Check if this demo is enabled
    if ! is_demo_enabled "$demo_name"; then
        warn "Demo '${demo_name}' is disabled in gif_config.yaml"
        exit 0
    fi

    log "Demo: ${DEMO_NAME}"
    log "Config: ${CONFIG_FILEPATH}"
    log "Output: ${OUTPUT_DIR}"
}

# ================================ Coverage ====================================

GIF_COVERAGE_DIR="/tmp/gif_coverage"
GIF_COVERAGERC=""
GIF_COVERAGE_ENABLED="false"

setup_coverage() {
    # Enable coverage tracing for GIF recording.
    # Installs the .pth file and sets env vars so all Python subprocesses
    # (including those spawned by pexpect) are traced.

    GIF_COVERAGERC="${PROJECT_ROOT}/gifs/.coveragerc"

    if [[ ! -f "$GIF_COVERAGERC" ]]; then
        warn "Coverage config not found: $GIF_COVERAGERC (skipping coverage)"
        return 0
    fi

    # Install the .pth file (temporary — removed in teardown_coverage).
    python -m gifs.automation.install_coverage_pth --install || {
        warn "Failed to install coverage .pth file (skipping coverage)"
        return 0
    }

    # Clean previous coverage data.
    rm -rf "$GIF_COVERAGE_DIR"
    mkdir -p "$GIF_COVERAGE_DIR"

    # Export so all child processes (asciinema -> python -> pexpect) inherit it.
    export COVERAGE_PROCESS_START="$GIF_COVERAGERC"
    GIF_COVERAGE_ENABLED="true"
    log "Coverage enabled (data -> ${GIF_COVERAGE_DIR})"
}

teardown_coverage() {
    # Uninstall the .pth file and extract coverage data.

    # Always uninstall the .pth file, even if coverage was not fully set up.
    python -m gifs.automation.install_coverage_pth --uninstall 2>/dev/null || true
    unset COVERAGE_PROCESS_START 2>/dev/null || true

    if [[ "$GIF_COVERAGE_ENABLED" != "true" ]]; then
        return 0
    fi

    local coverage_output="${OUTPUT_DIR}/${DEMO_NAME}_coverage.json"

    log "Extracting coverage data..."
    python -m gifs.automation.extract_coverage \
        --gif-name "$DEMO_NAME" \
        --output "$coverage_output" \
        --type "config-dependent" \
        --coverage-dir "$GIF_COVERAGE_DIR" || {
        warn "Coverage extraction failed (non-fatal)"
    }

    # Clean up temporary coverage files.
    rm -rf "$GIF_COVERAGE_DIR"
    GIF_COVERAGE_ENABLED="false"
}

# ================================ Recording ==================================

record_demo() {
    # Record a demo using asciinema
    # Usage: record_demo <python_module> [title] [rows] [cols] [idle_time_limit]

    local python_module="$1"
    local title="${2:-hledger-preprocessor ${DEMO_NAME} demo}"
    local rows="${3:-$DEFAULT_ROWS}"
    local cols="${4:-$DEFAULT_COLS}"
    local idle_time_limit="${5:-$DEFAULT_IDLE_TIME_LIMIT}"

    header "Recording: ${title}"

    # Remove old cast file
    rm -f "$CAST_FILE"

    # Headless, warning-free TUI runs (no TensorFlow/matplotlib window) and
    # focus markers from the TUI (gifs/automation/markers.py times the receipt
    # highlights from them).  Exported so the asciinema child inherits them.
    export HLEDGER_PREPROCESSOR_HEADLESS=1
    export MPLBACKEND=Agg
    export TUI_LABELLER_FOCUS_MARKERS=1

    # Build the --env list.  Include COVERAGE_PROCESS_START if coverage is on.
    local env_list="CONFIG_FILEPATH,PYTHONPATH,HLEDGER_PREPROCESSOR_HEADLESS,MPLBACKEND,TUI_LABELLER_FOCUS_MARKERS"
    if [[ "$GIF_COVERAGE_ENABLED" == "true" ]]; then
        env_list="${env_list},COVERAGE_PROCESS_START"
    fi

    if asciinema rec "$CAST_FILE" \
        --command="python -m ${python_module}" \
        --title "$title" \
        --idle-time-limit="$idle_time_limit" \
        --rows "$rows" \
        --cols "$cols" \
        --env="$env_list" \
        -y -q; then
        log "Recording completed -> ${CAST_FILE}"
        return 0
    else
        error "Recording failed!"
        return 1
    fi
}

# ================================ Post-processing ============================

postprocess_cast() {
    # Post-process the cast file to clean up escape sequences
    # Usage: postprocess_cast [cast_file]

    local cast_file="${1:-$CAST_FILE}"

    log "Post-processing cast file..."
    CAST_FILE="$cast_file" python -m gifs.automation.cast_postprocess
}

# ================================ GIF Generation =============================

generate_themed_gifs() {
    # Generate GIFs for all themes (or single theme based on config)
    # Usage: generate_themed_gifs [font_size] [line_height]

    local font_size="${1:-$DEFAULT_FONT_SIZE}"
    local line_height="${2:-$DEFAULT_LINE_HEIGHT}"

    # Reset generated GIFs array
    GENERATED_GIFS=()

    # Clean old GIFs if configured
    if [[ "$OUTPUT_CLEAN_BEFORE_GENERATE" == "true" ]]; then
        rm -f "${OUTPUT_DIR}/${DEMO_NAME}_"*.gif
    fi

    # Check if we should generate all themed GIFs or just one
    if [[ "$GENERATE_THEMED_GIFS" != "true" ]]; then
        # Generate only the default theme
        log "Generating single GIF (themed GIFs disabled)..."
        generate_single_gif "$CONFIG_DEFAULT_THEME" "$font_size" "$line_height"
        GENERATED_GIFS+=("$OUTPUT_GIF")
        return 0
    fi

    header "Generating themed GIFs (${#DEFAULT_THEMES[@]} themes)..."

    for theme_entry in "${DEFAULT_THEMES[@]}"; do
        local theme_name="${theme_entry%%:*}"
        local theme_value="${theme_entry#*:}"
        local output_file="${OUTPUT_DIR}/${DEMO_NAME}_${theme_name}.gif"

        log "  Generating ${theme_name}..."

        if "$AGG_CMD" "$CAST_FILE" "$output_file" \
            --theme "$theme_value" \
            --font-size "$font_size" \
            --renderer resvg \
            --idle-time-limit "$DEFAULT_IDLE_TIME_LIMIT" \
            --line-height "$line_height" 2>/dev/null; then
            GENERATED_GIFS+=("$output_file")
            debug "    → ${output_file}"
        else
            warn "    Failed to generate ${theme_name}, skipping..."
        fi
    done

    log "Generated ${#GENERATED_GIFS[@]} theme variants"
}

generate_single_gif() {
    # Generate a single GIF with a specific theme
    # Usage: generate_single_gif [theme_name] [font_size] [line_height]

    local theme_name="${1:-$CONFIG_DEFAULT_THEME}"
    local font_size="${2:-$DEFAULT_FONT_SIZE}"
    local line_height="${3:-$DEFAULT_LINE_HEIGHT}"
    local theme_value=""

    # Find theme value
    for theme_entry in "${DEFAULT_THEMES[@]}"; do
        if [[ "${theme_entry%%:*}" == "$theme_name" ]]; then
            theme_value="${theme_entry#*:}"
            break
        fi
    done

    if [[ -z "$theme_value" ]]; then
        error "Unknown theme: ${theme_name}"
        return 1
    fi

    log "Generating ${theme_name} GIF..."

    # --idle-time-limit is passed EXPLICITLY (same value asciinema recorded
    # with) so the rendered timeline is deterministic and markers.py can
    # reproduce it exactly.
    if "$AGG_CMD" "$CAST_FILE" "$OUTPUT_GIF" \
        --theme "$theme_value" \
        --font-size "$font_size" \
        --renderer resvg \
        --idle-time-limit "$DEFAULT_IDLE_TIME_LIMIT" \
        --line-height "$line_height"; then
        log "  → ${OUTPUT_GIF}"
        return 0
    else
        error "Failed to generate GIF"
        return 1
    fi
}

# ================================ Showcase ===================================

create_showcase() {
    # Combine all themed GIFs into a showcase
    # Usage: create_showcase

    # Skip if showcase generation is disabled
    if [[ "$GENERATE_SHOWCASE" != "true" ]]; then
        debug "Showcase generation disabled in config"
        return 0
    fi

    if [[ ${#GENERATED_GIFS[@]} -eq 0 ]]; then
        warn "No GIFs to combine into showcase"
        return 1
    fi

    # Need at least 2 GIFs for a meaningful showcase
    if [[ ${#GENERATED_GIFS[@]} -lt 2 ]]; then
        debug "Only one GIF generated, skipping showcase"
        return 0
    fi

    if ! command -v gifsicle >/dev/null 2>&1; then
        debug "gifsicle missing, skipping showcase"
        return 0
    fi

    header "Creating showcase..."

    gifsicle --merge "${GENERATED_GIFS[@]}" -o "$SHOWCASE_GIF"

    log "Showcase: ${SHOWCASE_GIF} ($(du -h "$SHOWCASE_GIF" | cut -f1))"
}

set_default_gif() {
    # Set the default GIF (copy first themed GIF or specify one)
    # Usage: set_default_gif [source_gif]

    local source_gif="${1:-${GENERATED_GIFS[0]:-}}"

    if [[ -z "$source_gif" || ! -f "$source_gif" ]]; then
        error "No source GIF available for default"
        return 1
    fi

    if [[ "$(realpath "$source_gif")" != "$(realpath "$OUTPUT_GIF")" ]]; then
        cp "$source_gif" "$OUTPUT_GIF"
    fi
    log "Default GIF: ${OUTPUT_GIF} (from $(basename "$source_gif"))"
}

optimize_gif() {
    # Optimize a GIF using gifsicle (lossless)
    # Usage: optimize_gif [gif_file]

    # Skip if optimization is disabled
    if [[ "$OUTPUT_OPTIMIZE" != "true" ]]; then
        debug "GIF optimization disabled in config"
        return 0
    fi

    local gif_file="${1:-$OUTPUT_GIF}"

    if ! command -v gifsicle >/dev/null 2>&1; then
        debug "gifsicle missing, skipping optimisation"
        return 0
    fi

    log "Optimizing $(basename "$gif_file")..."
    gifsicle -O3 -o "${gif_file}.tmp" "$gif_file" && mv "${gif_file}.tmp" "$gif_file"
    log "  Size: $(du -h "$gif_file" | cut -f1)"
}

# ================================ MP4 Conversion ==============================

convert_gif_to_mp4() {
    # Convert a GIF to MP4 for GitHub README (pausable video)
    # Usage: convert_gif_to_mp4 [gif_file]
    # Output: Creates an MP4 file alongside the GIF with the same base name
    #
    # GitHub supports HTML5 video tags which allow users to pause/play videos.
    # GIFs autoplay and cannot be paused, making MP4 a better choice for demos.

    local gif_file="${1:-$OUTPUT_GIF}"
    local mp4_file="${gif_file%.gif}.mp4"

    if [[ ! -f "$gif_file" ]]; then
        warn "GIF file not found: $gif_file"
        return 1
    fi

    log "Converting $(basename "$gif_file") → MP4..."

    # Convert GIF to MP4 with settings optimized for GitHub:
    # - H.264 codec for maximum browser compatibility
    # - yuv420p pixel format for compatibility
    # - CRF 23 for good quality/size balance
    # - Scale to even dimensions (required by H.264)
    # - Reasonable framerate from GIF
    if ffmpeg -y -i "$gif_file" \
        -movflags faststart \
        -pix_fmt yuv420p \
        -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" \
        -c:v libx264 \
        -crf 23 \
        -preset medium \
        "$mp4_file" 2>/dev/null; then
        log "  → ${mp4_file} ($(du -h "$mp4_file" | cut -f1))"
        return 0
    else
        error "Failed to convert $(basename "$gif_file") to MP4"
        return 1
    fi
}

convert_all_gifs_to_mp4() {
    # Convert all generated GIFs to MP4
    # Usage: convert_all_gifs_to_mp4

    if [[ ${#GENERATED_GIFS[@]} -eq 0 ]]; then
        warn "No GIFs to convert to MP4"
        return 1
    fi

    header "Converting GIFs to MP4..."

    local converted=0
    for gif in "${GENERATED_GIFS[@]}"; do
        if convert_gif_to_mp4 "$gif"; then
            ((converted++))
        fi
    done

    # Also convert the default GIF if it exists
    if [[ -f "$OUTPUT_GIF" ]]; then
        convert_gif_to_mp4 "$OUTPUT_GIF"
    fi

    log "Converted ${converted} GIFs to MP4"
}

# ================================ Summary ====================================

print_summary() {
    # Print a summary of generated files
    # Usage: print_summary

    local demo_path="gifs/${DEMO_NAME}"
    local mp4_file="${OUTPUT_GIF%.gif}.mp4"

    echo
    header "Summary"
    echo

    if [[ ${#GENERATED_GIFS[@]} -gt 0 ]]; then
        log "Theme variants:"
        for gif in "${GENERATED_GIFS[@]}"; do
            echo "   - $(basename "$gif") ($(du -h "$gif" | cut -f1))"
        done
        echo
    fi

    if [[ -f "$SHOWCASE_GIF" ]]; then
        log "Showcase: $(basename "$SHOWCASE_GIF") ($(du -h "$SHOWCASE_GIF" | cut -f1))"
    fi

    if [[ -f "$OUTPUT_GIF" ]]; then
        log "Default GIF: $(basename "$OUTPUT_GIF") ($(du -h "$OUTPUT_GIF" | cut -f1))"
    fi

    if [[ -f "$mp4_file" ]]; then
        log "Default MP4: $(basename "$mp4_file") ($(du -h "$mp4_file" | cut -f1))"
    fi

    echo
    echo "Add to README.md (GIF - auto-plays, not pausable):"
    echo
    echo "  ![${DEMO_NAME} demo](${demo_path}/output/${DEMO_NAME}.gif)"
    echo
    echo "For pausable MP4 on GitHub:"
    echo "  1. Edit README.md on GitHub.com"
    echo "  2. Drag-drop the MP4 file into the editor"
    echo "  3. GitHub generates a user-images.githubusercontent.com URL"
    echo "  4. Place that URL on its own line (bare URL, no markdown):"
    echo
    echo "  https://user-images.githubusercontent.com/YOUR_ID/VIDEO_ID.mp4"
    echo
}

# ================================ Full Pipeline ==============================

run_full_pipeline() {
    # Run the complete demo generation pipeline
    # Usage: run_full_pipeline <python_module> [title] [rows] [cols]

    local python_module="$1"
    local title="${2:-hledger-preprocessor ${DEMO_NAME}}"
    local rows="${3:-$DEFAULT_ROWS}"
    local cols="${4:-$DEFAULT_COLS}"

    # 0. Enable coverage tracing (installs .pth, sets env vars)
    setup_coverage

    # 1. Record
    record_demo "$python_module" "$title" "$rows" "$cols" || {
        teardown_coverage; exit 1;
    }

    # 1b. Extract coverage and uninstall .pth before post-processing
    teardown_coverage

    # 2. Post-process
    postprocess_cast || exit 1

    # 3. Generate themed GIFs
    generate_themed_gifs || exit 1

    # 4. Create showcase
    create_showcase || true  # Don't fail if showcase fails

    # 5. Set default and optimize
    set_default_gif || exit 1
    optimize_gif || true

    # 6. Convert GIFs to MP4 for pausable GitHub README videos
    convert_all_gifs_to_mp4 || true  # Don't fail if MP4 conversion fails

    # 7. Summary
    print_summary
}
# test
