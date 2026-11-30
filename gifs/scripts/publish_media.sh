#!/usr/bin/env bash
# =============================================================================
# publish_media.sh — stage the demo videos the site shows, for git.
#
#   gifs/scripts/publish_media.sh            # git add -f every referenced video
#   gifs/scripts/publish_media.sh --dry-run  # list them only
#
# Videos are gitignored (*.mp4): every recording writes many, and only the
# ones a story shows belong in the repository.  This stages exactly those
# (every story's gif_video, found as gifs/*/output/<stem>.mp4) plus
# gifs/media-manifest.json, the run fingerprint of each video, so the
# commit says which golden run every video shows.  Commit and push them with
# the rest; the deploy job ("Deploy User Story Docs") copies them into the
# site.  A re-recorded video is a changed tracked file: stage it again.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

cd "$PROJECT_ROOT"

# Videos the site references = every story's gif_video stem (+ .mp4).
mapfile -t FILES < <(python - <<'PY'
import json, sys
from pathlib import Path
import yaml
root = Path(".")
data = yaml.safe_load((root / "user_stories/dag/userstory_dag_data.yaml").read_text())
stems = sorted({s["gif_video"] for s in data["stories"] if s.get("gif_video")})
found, missing = [], []
for stem in stems:
    hits = sorted((root / "gifs").glob(f"*/output/{stem}.mp4"))
    (found if hits else missing).append(hits[0] if hits else stem)
manifest = {}
for mp4 in found:
    sidecar = mp4.with_name(mp4.stem + "_markers.json")
    if sidecar.exists():
        fp = json.loads(sidecar.read_text()).get("run_fingerprint")
        if fp:
            manifest[mp4.name] = fp
Path("gifs/media-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
for mp4 in found:
    print(mp4)
if missing:
    print("MISSING: " + ", ".join(missing), file=sys.stderr)
PY
)

echo "Videos referenced by the site: ${#FILES[@]}"
printf '  %s\n' "${FILES[@]}"
if [[ $DRY_RUN -eq 1 ]]; then
    echo "(dry run) would stage them with git add -f, plus gifs/media-manifest.json"
    exit 0
fi

git add -f -- "${FILES[@]}" gifs/media-manifest.json
echo "Staged ${#FILES[@]} videos + gifs/media-manifest.json; commit and push them."
