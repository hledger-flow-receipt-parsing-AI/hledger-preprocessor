"""Print a scenario's ``recording:`` metadata as shell assignments.

Used by ``gifs/scripts/record_scenario.sh``::

    eval "$(python -m scenarios.harness.recording_info US-2b.3)"
    # SCENARIO_SLUG, DEMO_DIR, DEMO_TITLE, TUI_NODE, GIF_VIDEO, STITCH
"""

from __future__ import annotations

import shlex
import sys

from .manifest import load_manifest


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: recording_info <SCENARIO_ID>", file=sys.stderr)
        return 2
    manifest = load_manifest(args[0])
    recording = manifest.data.get("recording")
    if not recording:
        print(
            f"{manifest.id} has no recording: block in its manifest",
            file=sys.stderr,
        )
        return 1
    values = {
        "SCENARIO_SLUG": manifest.slug,
        "DEMO_DIR": recording["demo_dir"],
        "DEMO_TITLE": recording.get("title", manifest.title),
        "TUI_NODE": recording["tui_node"],
        "GIF_VIDEO": manifest.gif_video,
        "STITCH": " ".join(recording.get("stitch", [])),
    }
    for key, value in values.items():
        print(f"{key}={shlex.quote(str(value))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
