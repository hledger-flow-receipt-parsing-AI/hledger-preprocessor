"""E2E test for the US-2b.1 demo recording (gifs/2b_label_receipt).

Runs ``gifs/scripts/record_scenario.sh`` through the ``generate.sh`` wrapper:
one real TUI run under asciinema, agg rendering, the focus-marker sidecar,
the typed input segments and the stitched full-path video.  Slow (minutes)
and skipped when the recording tools are not installed.
"""

from test.gif.gif_test_helpers import run_gif_test

import pytest

pytestmark = pytest.mark.slow


def test_gif_2b_label_receipt(temp_finance_root, monkeypatch):
    """The US-2b.1 recording completes and produces GIF + MP4."""
    run_gif_test(
        temp_finance_root=temp_finance_root,
        monkeypatch=monkeypatch,
        demo_name="2b_label_receipt",
        gif_subdir="2b_label_receipt",
        timeout=900,
        needs_config=False,  # the scenario materialises its own fixtures
    )
