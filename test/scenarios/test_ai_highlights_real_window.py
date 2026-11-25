"""The receipt preview boxes the text behind the focused question's AI
suggestion (hledger-ai UI-7), seen on screen.

One real run on a virtual display (xvfb-run), on invented data: trained
models, the real labelling TUI over a PTY, and the real TkAgg preview
window. The screen is grabbed at every question and the light-green pixels
of the boxes are counted (highlight_window_driver.py). A second run with
``--no-receipt-highlights`` must show none.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

import pytest

DRIVER = Path(__file__).resolve().parent / "highlight_window_driver.py"
_missing = [
    name
    for name in ("pexpect", "pyte", "tui_labeller", "hledger_ai", "rapidocr")
    if importlib.util.find_spec(name) is None
]
if not shutil.which("hledger"):
    _missing.append("hledger")
if not shutil.which("xvfb-run"):
    _missing.append("xvfb-run")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(bool(_missing), reason=f"missing: {_missing}"),
    pytest.mark.skipif(
        bool(os.environ.get("CI"))
        and not os.environ.get("SCENARIO_FORCE_REAL_RUN"),
        reason="real PTY-driven TUI run with a window; local only",
    ),
]


def _run(work: Path, flags: List[str]) -> Dict[str, int]:
    out = subprocess.run(
        [
            "xvfb-run",
            "-a",
            "-s",
            "-screen 0 1600x1200x24",
            sys.executable,
            str(DRIVER),
            str(work),
            *flags,
        ],
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"},
        timeout=900,
    )
    lines = [ln for ln in out.stdout.splitlines() if ln.startswith("RESULT=")]
    assert lines, f"driver failed:\n{out.stdout[-3000:]}\n{out.stderr[-3000:]}"
    return json.loads(lines[-1][len("RESULT=") :])


def test_boxes_mark_the_evidence_on_the_receipt_window(tmp_path: Path) -> None:
    counts = _run(tmp_path, [])

    assert counts["saved"] == 1
    # The date and time, the amount, the tax: the printed values.
    assert counts["date"] > 0
    assert counts["amount"] > 0
    assert counts["total_tax"] > 0
    # The payment account: the payment lines of the receipt.
    assert counts["bank_account"] > 0
    # Every label has the same currency: nothing to tell apart, no box.
    assert counts["currency"] == 0
    # Alt+h takes the boxes away and brings them back.
    assert counts["bank_account_off"] == 0
    assert counts["bank_account_on"] > 0

    # The receipt labelled above is unlabelled again; the trained models
    # of this work directory are reused.
    for folder in (tmp_path / "finance" / "receipt_labels").iterdir():
        if not folder.name.startswith("history_"):
            shutil.rmtree(folder)

    counts = _run(tmp_path, ["--no-receipt-highlights"])

    assert counts["saved"] == 1
    assert counts["date"] == 0
    assert counts["amount"] == 0
    assert counts["bank_account"] == 0
