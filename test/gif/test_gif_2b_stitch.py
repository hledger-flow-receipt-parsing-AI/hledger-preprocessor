"""Stitch the US-2b.1 full-path video from the scenario's recorded segments.

Uses the manifest's ``recording.stitch`` list exactly as
``gifs/scripts/record_scenario.sh`` does, and checks that every DAG node the
manifest promises (``recording.segment_markers`` + ``tui_node``) has a marker
in temporal order and that the TUI segment is the golden run.  Skips when the
segments have not been recorded on this machine.
"""

import json
import shutil
import sys
from test.gif.gif_test_helpers import get_project_root

import pytest

pytestmark = pytest.mark.slow

SCENARIO_ID = "US-2b.1"


def _flatten(value) -> list:
    if isinstance(value, dict):
        return [m for v in value.values() for m in _flatten(v)]
    if isinstance(value, list):
        return [m for v in value for m in _flatten(v)]
    return [value]


def test_stitch_2b1_full_path(tmp_path, monkeypatch):
    project_root = get_project_root()
    monkeypatch.chdir(project_root)
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg/ffprobe not installed")
    from gifs.automation.stitch_full_path import (
        resolve_scenario_segments,
        stitch,
    )
    from scenarios.harness import load_manifest

    manifest = load_manifest(SCENARIO_ID)
    recording = manifest.data["recording"]
    out_dir = project_root / "gifs" / recording["demo_dir"] / "output"
    tui_mp4 = out_dir / f"{recording['demo_dir']}.mp4"
    segments = resolve_scenario_segments(
        scenario_id=SCENARIO_ID, tui_mp4=tui_mp4
    )
    missing = [str(s) for s in segments if not s.exists()]
    if missing:
        pytest.skip(
            "segments not recorded here (gifs/scripts/record_scenario.sh "
            f"{SCENARIO_ID}): {missing}"
        )

    output = tmp_path / f"{manifest.gif_video}.mp4"
    merged = stitch(segments=segments, output=output)

    assert output.exists() and output.stat().st_size > 10_000
    expected = _flatten(recording["segment_markers"]) + [recording["tui_node"]]
    for marker_id in expected:
        assert (
            marker_id in merged
        ), f"{marker_id} missing from stitched markers; found {sorted(merged)}"
    # The manifest lists segments in stitch order, so their markers must be
    # non-decreasing in the merged timeline.
    times = [merged[k] for k in expected]
    assert times == sorted(times), f"markers out of order: {expected}"

    data = json.loads(
        output.with_name(f"{manifest.gif_video}_markers.json").read_text()
    )
    assert len(data["segments"]) == len(segments)
    golden = json.loads(manifest.run_record_path.read_text())
    assert data.get("run_fingerprint") == golden.get("fingerprint"), (
        "the recorded TUI segment is not the golden run; re-record "
        f"({data.get('run_fingerprint')} != {golden.get('fingerprint')})"
    )
