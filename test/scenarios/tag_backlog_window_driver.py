"""Driver for test_tag_backlog_receipt_window: run under xvfb-run.

Builds the finance root of test_tag_backlog_real_tui (invented data), runs
``--tag-backlog`` in a terminal, presses Enter on the card receipt and looks
at the X screen: is there a window, and does it show a photo (many light
pixels, the paper of the rendered receipt)?  Then Esc (the window goes),
Enter (it is back) and q.  Prints one line ``RESULT={...}``.

Usage: python tag_backlog_window_driver.py <work dir>
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pexpect
from PIL import ImageGrab

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # the repository: scenarios, test


def _windows() -> list[str]:
    tree = subprocess.run(
        ["xwininfo", "-root", "-tree"], capture_output=True, text=True
    ).stdout
    return [line.strip() for line in tree.splitlines() if "Figure" in line]


def _light_pixels() -> int:
    image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).convert("L")
    return sum(1 for value in image.getdata() if value > 200)


def main(work: Path) -> None:
    from test.scenarios.test_tag_backlog_real_tui import _env, _finance_root

    home, stubs = work / "home", work / "stubs"
    home.mkdir(parents=True)
    stubs.mkdir()
    root, config_path = _finance_root(work)
    env = _env(home=home, stub_dir=stubs)
    env.pop("HLEDGER_PREPROCESSOR_HEADLESS", None)
    env["MPLBACKEND"] = "TkAgg"
    result: dict = {}
    child = pexpect.spawn(
        "bash",
        [
            "-c",
            (
                f"cd {root} && hledger_preprocessor --config {config_path}"
                " --tag-backlog"
            ),
        ],
        env=env,
        dimensions=(40, 160),
        timeout=90,
        encoding="utf-8",
    )
    try:
        child.expect("Ekoplaza")
        child.expect("q quit")
        result["windows_before"] = len(_windows())
        result["light_before"] = _light_pixels()
        child.send("\r")
        child.expect("Esc closes the receipt", timeout=60)
        time.sleep(2)  # the window maps, the pump paints it
        result["windows_after"] = len(_windows())
        result["light_after"] = _light_pixels()
        child.send("\x1b")
        child.expect("q quit", timeout=30)
        time.sleep(1)
        result["windows_after_esc"] = len(_windows())
        child.send("\r")
        child.expect("Esc closes the receipt", timeout=60)
        time.sleep(2)
        result["windows_again"] = len(_windows())
        child.send("q")
        child.expect(pexpect.EOF, timeout=30)
        time.sleep(1)
        result["windows_at_end"] = len(_windows())
    finally:
        child.close(force=True)
    print("RESULT=" + json.dumps(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
