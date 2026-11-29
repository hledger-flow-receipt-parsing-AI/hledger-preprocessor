"""Enter in ``--tag-backlog`` opens the receipt's photo in a real window.

One real run on a virtual display (xvfb-run), on invented data (the
scenario's rendered receipt): before Enter no window, after it a window
that shows a photo, after Esc none, after Enter one again, after q none.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

# The same marks as the other real runs: slow, local only, real tools.
from .test_ai_suggestions_real_tui import pytestmark  # noqa: F401

DRIVER = Path(__file__).with_name("tag_backlog_window_driver.py")


@pytest.mark.skipif(
    not (shutil.which("xvfb-run") and shutil.which("xwininfo")),
    reason="needs xvfb-run and xwininfo",
)
def test_enter_shows_the_receipt_and_esc_closes_it(tmp_path: Path) -> None:
    out = subprocess.run(
        [
            "xvfb-run",
            "-a",
            "-s",
            "-screen 0 1600x1200x24",
            sys.executable,
            str(DRIVER),
            str(tmp_path / "work"),
        ],
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"},
        timeout=300,
    )
    lines = [ln for ln in out.stdout.splitlines() if ln.startswith("RESULT=")]
    assert lines, f"driver failed:\n{out.stdout[-3000:]}\n{out.stderr[-3000:]}"
    result = json.loads(lines[-1][len("RESULT=") :])

    assert result["windows_before"] == 0
    assert result["windows_after"] >= 1
    # The photo is on the screen: many more light pixels than before.
    assert result["light_after"] > result["light_before"] + 50_000, result
    assert result["windows_after_esc"] == 0
    assert result["windows_again"] >= 1
    assert result["windows_at_end"] == 0
