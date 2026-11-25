"""Driver for test_ai_highlights_real_window: run under xvfb-run.

Labels the US-2b.1 scenario receipt with the real TUI while the receipt
preview window (TkAgg) is on the virtual display, grabbing the screen at
every question to count light-green pixels (the highlight boxes). Prints
``RESULT=<json>``. Invented data only; the home directory is replaced.

Usage: python highlight_window_driver.py <work dir> [labeller flags ...]
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import yaml
from PIL import ImageGrab

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.chdir(REPO_ROOT)

from test_ai_suggestions_real_tui import (  # noqa: E402
    Tui,
    _seed_labelled_receipts,
)

from gifs.automation.receipt_editor import (  # noqa: E402
    _precreate_rotation_and_crop_metadata,
)
from scenarios.harness.manifest import load_manifest  # noqa: E402
from scenarios.harness.materialize import materialize  # noqa: E402

ALT_A = "\x1ba"  # accept the first suggestion
ALT_H = "\x1bh"


def _light_green(image) -> int:
    arr = np.asarray(image.convert("RGB")).astype(int)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    return int(
        ((abs(r - 144) < 40) & (abs(g - 238) < 30) & (abs(b - 144) < 40)).sum()
    )


def main() -> None:
    work = Path(sys.argv[1])
    flags = sys.argv[2:]
    home, root, shots = work / "home", work / "finance", work / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    if not root.exists():
        home.mkdir(parents=True)
        paths = materialize(load_manifest("US-2b.1"), str(root))
        _seed_labelled_receipts(root=root, count=16)
        _precreate_rotation_and_crop_metadata(
            yaml.safe_load(Path(paths["config"]).read_text())
        )
    config = str(next(root.glob("config*.yaml")))
    env = {
        **{
            k: v
            for k, v in os.environ.items()
            if k not in ("WAYLAND_DISPLAY", "HLEDGER_PREPROCESSOR_HEADLESS")
        },
        "HOME": str(home),
        "PATH": (
            f"{Path(sys.executable).parent}{os.pathsep}"
            f"{Path.home() / '.local' / 'bin'}{os.pathsep}{os.environ['PATH']}"
        ),
        "MPLBACKEND": "TkAgg",
        "TUI_LABELLER_FOCUS_MARKERS": "1",
    }
    if not list(home.glob(".hledger-ai/*/models/rapidocr-linear")):
        trained = subprocess.run(
            [
                sys.executable,
                "-m",
                "hledger_preprocessor",
                "--config",
                config,
                "--train",
                "priors",
                "rapidocr-linear",
            ],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )
        if trained.returncode != 0:
            raise SystemExit(trained.stdout[-2000:] + trained.stderr[-2000:])

    def grab(name: str) -> int:
        time.sleep(1.2)  # let the window repaint
        image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        image.save(shots / f"{name}.png")
        return _light_green(image)

    counts = {}
    tui = Tui(
        command=(
            f"cd {root} && hledger_preprocessor --config {config}"
            f" --tui-label-receipts {' '.join(flags)}"
        ),
        env=env,
    )
    try:
        tui.expect_text("Can you see")
        tui.send("\r")
        tui.wait_focus("date")
        counts["date"] = grab("date")
        tui.send("\r")
        tui.wait_focus("is_withdrawal")
        tui.send("n")
        for question_id in ("category", "bank_account", "currency", "amount"):
            tui.wait_focus(question_id)
            counts[question_id] = grab(question_id)
            if question_id == "bank_account":
                tui.send(ALT_H)
                counts["bank_account_off"] = grab("bank_account_off")
                tui.send(ALT_H)
                counts["bank_account_on"] = grab("bank_account_on")
            tui.send(ALT_A)
        tui.wait_focus("change")
        tui.send(ALT_A)
        tui.wait_focus("add_another")
        tui.send("n")
        tui.wait_focus("address_selector")
        tui.send(ALT_A)
        tui.wait_focus("subtotal")
        tui.send("\r")
        tui.wait_focus("total_tax")
        counts["total_tax"] = grab("total_tax")
        tui.send(ALT_A)
        tui.wait_focus("done")
        tui.send("\r")
        tui.child.expect("Saved manual label", timeout=60)
        counts["saved"] = 1
    finally:
        tui.close()
    print("RESULT=" + json.dumps(counts))


if __name__ == "__main__":
    main()
