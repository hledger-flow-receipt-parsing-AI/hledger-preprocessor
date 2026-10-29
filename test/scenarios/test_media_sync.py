"""Always-on guards tying each scenario's recorded media to its golden run.

No TUI, no ffmpeg: these read the committed marker sidecars, golden run records,
DAG data and receipt boxes, so they run in CI and fail the build when any of
them drift:

* the TUI segment's sidecar exists and carries the fingerprint of the SAME run
  the golden record holds (a code change that alters the run turns this red
  until ``gifs/scripts/record_scenario.sh <id>`` is re-run);
* every node on the story's demo path has a real marker in the stitched
  video (no synthetic timestamps exist any more);
* every field the TUI focused during the recording has a box on the receipt
  image (or is listed in the manifest's ``receipt.no_box``).
"""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DAG_DIR = REPO_ROOT / "user_stories" / "dag"
if str(DAG_DIR) not in sys.path:
    sys.path.insert(0, str(DAG_DIR))

from story_components import get_story_by_id, load_dag_data  # noqa: E402

from scenarios.harness.manifest import all_manifests  # noqa: E402

GIFS = REPO_ROOT / "gifs"
RECEIPTS = GIFS / "assets" / "receipts"
# TUI steps that have no text on a receipt.
DEFAULT_NO_BOX = {
    "is_withdrawal",
    "add_another",
    "add_another_2",
    "address_selector",
    "match_choice",
    "done",
}

MANIFESTS = {m.id: m for m in all_manifests() if m.data.get("recording")}
IDS = sorted(MANIFESTS)


def _sidecar(manifest, *, stitched: bool) -> Path:
    recording = manifest.data["recording"]
    stem = manifest.gif_video if stitched else recording["demo_dir"]
    return GIFS / recording["demo_dir"] / "output" / f"{stem}_markers.json"


def _load(path: Path) -> dict:
    assert path.exists(), (
        f"{path.relative_to(REPO_ROOT)} missing — record it with "
        "`gifs/scripts/record_scenario.sh <scenario>`"
    )
    return json.loads(path.read_text())


@pytest.mark.parametrize("scenario_id", IDS)
def test_recorded_run_matches_the_golden(scenario_id) -> None:
    manifest = MANIFESTS[scenario_id]
    sidecar = _load(_sidecar(manifest, stitched=False))
    golden = json.loads(manifest.run_record_path.read_text())
    assert sidecar.get("source") == "focus", (
        "the recording did not receive focus markers from the TUI; record "
        "with TUI_LABELLER_FOCUS_MARKERS=1 (record_scenario.sh sets it)"
    )
    assert sidecar.get("run_fingerprint") == golden.get("fingerprint"), (
        f"{scenario_id}: the recorded run ({sidecar.get('run_fingerprint')}) "
        f"is not the golden run ({golden.get('fingerprint')}); re-record or "
        "regenerate the golden so video, tests and DAG agree"
    )


@pytest.mark.parametrize("scenario_id", IDS)
def test_stitched_video_marks_every_demo_path_node(scenario_id) -> None:
    manifest = MANIFESTS[scenario_id]
    story = get_story_by_id(data=load_dag_data(), story_id=scenario_id)
    assert story is not None, f"{scenario_id} not in userstory_dag_data.yaml"
    paths = story.get("demo_paths") or story.get("paths") or []
    nodes = [n for n in (paths[0] if paths else [])]
    markers = _load(_sidecar(manifest, stitched=True))["markers"]
    missing = [n for n in nodes if n not in markers]
    assert not missing, (
        f"{scenario_id}: demo_paths nodes with no marker in the stitched "
        f"video: {missing} — add the segment to recording.stitch or drop the "
        "node from demo_paths"
    )


@pytest.mark.parametrize("scenario_id", IDS)
def test_every_focused_field_has_a_receipt_box(scenario_id) -> None:
    manifest = MANIFESTS[scenario_id]
    tui_node = manifest.data["recording"]["tui_node"]
    markers = _load(_sidecar(manifest, stitched=False))["markers"]
    fields = {
        key.split("__", 1)[1]
        for key in markers
        if key.startswith(tui_node + "__")
    }
    assert fields, f"{scenario_id}: no field markers under {tui_node}"
    stem = manifest.fixtures["receipt_image_stem"]
    boxes = json.loads((RECEIPTS / f"{stem}_boxes.json").read_text())
    no_box = DEFAULT_NO_BOX | set(
        manifest.data.get("receipt", {}).get("no_box", [])
    )
    missing = sorted(fields - set(boxes["fields"]) - no_box)
    assert not missing, (
        f"{scenario_id}: focused fields without a box on {stem}.png: "
        f"{missing} — extend gifs/automation/receipt_renderer.py or list them "
        "under receipt.no_box in the manifest"
    )
