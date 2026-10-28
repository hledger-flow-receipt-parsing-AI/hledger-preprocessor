#!/usr/bin/env bash
# =============================================================================
# ensure_tools.sh — install / verify everything needed to record the demo
# GIFs and build the user-story site on ANY machine (Linux x86_64/aarch64,
# macOS).  Idempotent: re-running only reports.
#
#   gifs/scripts/ensure_tools.sh            # install what is missing
#   gifs/scripts/ensure_tools.sh --check    # report only, exit 1 if incomplete
#
# What it does
#   python    : pip-installs asciinema (recorder), pexpect, Pillow into the
#               active Python (the hledger_preprocessor conda env, or any venv
#               where hledger_preprocessor is importable)
#   agg       : downloads the asciinema/agg release binary for this platform
#               into $AGG_INSTALL_DIR (default ~/.local/bin) as `agg` with an
#               `asciinema-agg` alias (common.sh accepts either name)
#   ffmpeg    : required for MP4 conversion / stitching (apt, dnf, brew hints)
#   gifsicle  : optional (GIF optimisation is skipped when absent)
#   jq        : optional (display/status.py falls back to Python)
#   hledger, hledger-flow, tui_labeller: required to run the real TUI demos
# =============================================================================
set -euo pipefail

AGG_VERSION="${AGG_VERSION:-v1.9.0}"
INSTALL_DIR="${AGG_INSTALL_DIR:-$HOME/.local/bin}"
PY="${PYTHON:-python}"
CHECK_ONLY=0
[[ "${1:-}" == "--check" ]] && CHECK_ONLY=1

GREEN="$(tput setaf 2 2>/dev/null || true)"; YELLOW="$(tput setaf 3 2>/dev/null || true)"
RED="$(tput setaf 1 2>/dev/null || true)"; RESET="$(tput sgr0 2>/dev/null || true)"
ok()   { echo "${GREEN}[ok]${RESET}   $*"; }
warn() { echo "${YELLOW}[warn]${RESET} $*"; }
fail() { echo "${RED}[miss]${RESET} $*"; MISSING=1; }
MISSING=0

# ── Python packages ──────────────────────────────────────────────────────────
pip_pkgs=(asciinema==2.4.0 pexpect Pillow)
if "$PY" -c "import asciinema, pexpect, PIL" 2>/dev/null; then
    ok "python packages: asciinema, pexpect, Pillow ($("$PY" -c 'import sys; print(sys.executable)'))"
elif [[ $CHECK_ONLY -eq 1 ]]; then
    fail "python packages missing: run '$PY -m pip install ${pip_pkgs[*]}'"
else
    echo "Installing ${pip_pkgs[*]} into $("$PY" -c 'import sys; print(sys.executable)') ..."
    "$PY" -m pip install --quiet "${pip_pkgs[@]}"
    ok "python packages installed"
fi

for mod in hledger_preprocessor tui_labeller; do
    if "$PY" -c "import $mod" 2>/dev/null; then
        ok "python module $mod importable"
    else
        hint="pip install -e ."
        [[ "$mod" == "tui_labeller" ]] && hint="pip install -e ../tui-image-labeller --no-deps"
        fail "python module $mod not importable — $hint"
    fi
done

# ── agg (asciinema → GIF renderer, a Rust binary) ────────────────────────────
agg_bin=""
command -v agg >/dev/null 2>&1 && agg_bin="$(command -v agg)"
[[ -z "$agg_bin" ]] && command -v asciinema-agg >/dev/null 2>&1 && agg_bin="$(command -v asciinema-agg)"
if [[ -n "$agg_bin" ]]; then
    ok "agg: $agg_bin ($("$agg_bin" --version 2>/dev/null | head -1))"
elif [[ $CHECK_ONLY -eq 1 ]]; then
    fail "agg not found — run this script without --check to download $AGG_VERSION"
else
    os="$(uname -s)"; arch="$(uname -m)"
    case "$os-$arch" in
        Linux-x86_64)   asset="agg-x86_64-unknown-linux-gnu" ;;
        Linux-aarch64)  asset="agg-aarch64-unknown-linux-gnu" ;;
        Linux-armv7l)   asset="agg-arm-unknown-linux-gnueabihf" ;;
        Darwin-x86_64)  asset="agg-x86_64-apple-darwin" ;;
        Darwin-arm64)   asset="agg-aarch64-apple-darwin" ;;
        *) fail "no agg release binary for $os-$arch; build it with 'cargo install --git https://github.com/asciinema/agg'"; asset="" ;;
    esac
    if [[ -n "$asset" ]]; then
        url="https://github.com/asciinema/agg/releases/download/${AGG_VERSION}/${asset}"
        mkdir -p "$INSTALL_DIR"
        echo "Downloading $url -> $INSTALL_DIR/agg ..."
        curl -fsSL "$url" -o "$INSTALL_DIR/agg"
        chmod +x "$INSTALL_DIR/agg"
        ln -sf "$INSTALL_DIR/agg" "$INSTALL_DIR/asciinema-agg"
        ok "agg installed: $("$INSTALL_DIR/agg" --version)"
        case ":$PATH:" in *":$INSTALL_DIR:"*) ;; *) warn "$INSTALL_DIR is not on PATH";; esac
    fi
fi

# ── Native tools ─────────────────────────────────────────────────────────────
pkg_hint() {  # pkg_hint <name>
    if command -v apt-get >/dev/null 2>&1; then echo "sudo apt-get install -y $1";
    elif command -v dnf >/dev/null 2>&1; then echo "sudo dnf install -y $1";
    elif command -v brew >/dev/null 2>&1; then echo "brew install $1";
    else echo "install $1 with your package manager"; fi
}
command -v asciinema >/dev/null 2>&1 && ok "asciinema: $(asciinema --version 2>&1 | head -1)" || fail "asciinema not on PATH (pip installs it into the active env's bin)"
command -v ffmpeg   >/dev/null 2>&1 && ok "ffmpeg: $(ffmpeg -version 2>/dev/null | head -1 | cut -d' ' -f1-3)" || fail "ffmpeg missing — $(pkg_hint ffmpeg)"
command -v gifsicle >/dev/null 2>&1 && ok "gifsicle present" || warn "gifsicle missing (optional; GIF optimisation skipped) — $(pkg_hint gifsicle)"
command -v jq       >/dev/null 2>&1 && ok "jq present" || warn "jq missing (optional; the demo falls back to Python)"
command -v hledger  >/dev/null 2>&1 && ok "hledger: $(hledger --version 2>/dev/null | head -1)" || fail "hledger missing — https://hledger.org/install.html"
command -v hledger-flow >/dev/null 2>&1 && ok "hledger-flow present" || fail "hledger-flow missing — https://github.com/apauley/hledger-flow/releases"

if [[ $MISSING -ne 0 ]]; then
    echo; echo "${RED}Some required tools are missing (see [miss] above).${RESET}"; exit 1
fi
echo; echo "${GREEN}All recording tools present.${RESET}"
