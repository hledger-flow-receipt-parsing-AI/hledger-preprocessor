"""The shop address list filters on typed letters, and a shop entered by
hand gets AI suggestions for its name and address parts.

One real end-to-end run on invented data only (the US-2b.1 scenario plus
sixteen invented labelled receipts, see test_ai_suggestions_real_tui):

  1. hledger-ai is trained on the invented labels (real OCR);
  2. the real ``--tui-label-receipts`` TUI is driven over a PTY to the
     "Select Shop Address" list: typed letters keep only the matching
     addresses, Backspace and Esc take them away again;
  3. "manual address" is chosen, and each manual address question shows
     suggestions read from the receipt, filled in, so Enter accepts them.

The home directory is replaced, so nothing touches the real
``~/.hledger-ai``.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

# pytestmark gives this test the same marks: slow, local only, real tools.
from .test_ai_suggestions_real_tui import pytestmark  # noqa: F401
from .test_ai_suggestions_real_tui import (
    ENTER,
    Tui,
    _questions,
    _seed_labelled_receipts,
    _suggested,
)

ESC = "\x1b"
BACKSPACE = "\x7f"
MANUAL = ("shop_name", "shop_street", "shop_house_nr", "shop_zipcode")
MANUAL += ("shop_city", "shop_country")


def _listed(screen: str) -> List[str]:
    """The numbers the address list shows: the rows under "Select Shop
    Address:" that start with a number."""
    rows = _questions(screen).splitlines()
    start = next(
        i for i, row in enumerate(rows) if "Select Shop Address" in row
    )
    numbers = []
    for row in rows[start + 1 :]:
        parts = row.strip().lstrip("> ").split(" ", 1)
        if len(parts) == 2 and parts[0].isdigit():  # "3 Shop: address"
            numbers.append(parts[0])
        elif not row.strip().startswith("Filter:"):
            break  # the typed number under the list, or the next question
    return numbers


def test_filter_the_address_list_then_enter_a_shop_by_hand(
    tmp_path: Path,
) -> None:
    from gifs.automation.receipt_editor import (
        _precreate_rotation_and_crop_metadata,
    )
    from scenarios.harness.manifest import load_manifest
    from scenarios.harness.materialize import materialize

    home, root = tmp_path / "home", tmp_path / "finance"
    home.mkdir()
    paths = materialize(load_manifest("US-2b.1"), str(root))
    _seed_labelled_receipts(root=root, count=16)
    import yaml

    _precreate_rotation_and_crop_metadata(
        yaml.safe_load(Path(paths["config"]).read_text())
    )
    env = {
        **os.environ,
        "HOME": str(home),
        "PATH": (
            f"{Path(sys.executable).parent}{os.pathsep}"
            f"{Path.home() / '.local' / 'bin'}{os.pathsep}{os.environ['PATH']}"
        ),
        "MPLBACKEND": "Agg",
        "HLEDGER_PREPROCESSOR_HEADLESS": "1",
        "TUI_LABELLER_FOCUS_MARKERS": "1",
    }
    trained = subprocess.run(
        [
            sys.executable,
            "-m",
            "hledger_preprocessor",
            "--config",
            paths["config"],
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
    assert trained.returncode == 0, (
        trained.stdout[-3000:] + trained.stderr[-3000:]
    )

    tui = Tui(
        command=(
            f"cd {root} && hledger_preprocessor --config {paths['config']}"
            " --tui-label-receipts"
        ),
        env=env,
    )
    screens: Dict[str, str] = {}
    try:
        tui.expect_text("Can you see")
        tui.send("\r")
        tui.wait_focus("date")
        tui.send(ENTER)
        tui.wait_focus("is_withdrawal")
        tui.send(ENTER)
        for question_id in (
            "category",
            "bank_account",
            "currency",
            "amount",
            "change",
        ):
            tui.wait_focus(question_id)
            tui.send(ENTER)
        tui.wait_focus("add_another")
        tui.send("n")

        screens["list"] = tui.wait_focus("address_selector")
        tui.send("fiets")
        screens["fiets"] = tui.settle()
        tui.send(BACKSPACE * 5)
        screens["cleared"] = tui.settle()
        tui.send("jans*spaak")
        screens["wildcard"] = tui.settle()
        tui.send(ESC)
        screens["esc"] = tui.settle(seconds=1.5)
        tui.send("no such shop")
        screens["nothing"] = tui.settle()
        tui.send(ENTER)  # only "manual address" is left: Enter takes it

        for question_id in MANUAL:
            screens[question_id] = tui.wait_focus(question_id)
            tui.send(ENTER)  # the best suggestion is filled in

        tui.wait_focus("subtotal")
        tui.send(ENTER)
        tui.wait_focus("total_tax")
        tui.send(ENTER)
        tui.wait_focus("done")
        tui.send(ENTER)
        tui.child.expect("Saved manual label", timeout=60)
    finally:
        tui.close()

    full = _listed(screens["list"])
    assert len(full) == 3, screens["list"]  # manual, Ekoplaza, Jansen
    fiets = _questions(screens["fiets"])
    assert "Filter: fiets  (1 of 2 match)" in fiets
    assert "Fietsenmaker Jansen" in fiets and "Ekoplaza" not in fiets
    assert "Filter:" not in _questions(screens["cleared"])
    assert "Ekoplaza" in _questions(screens["cleared"])
    assert "Fietsenmaker Jansen" in _questions(screens["wildcard"])
    assert "Ekoplaza" not in _questions(screens["wildcard"])
    assert "Filter:" not in _questions(screens["esc"])
    nothing = _questions(screens["nothing"])
    assert "(0 of 2 match)" in nothing and "manual address" in nothing

    for question_id in MANUAL:
        panel = _suggested(screens[question_id])
        assert panel and panel[0].startswith("Alt+a  "), (question_id, panel)

    labels = [
        json.loads(path.read_text())
        for path in (root / "receipt_labels").glob(
            "*/receipt_image_to_obj_label.json"
        )
        if not path.parent.name.startswith("history_")
    ]
    assert len(labels) == 1
    shop = labels[0]["shop_identifier"]
    # Accepted with Enter alone: what the receipt prints.
    assert shop["name"] == "Ekoplaza"
    assert shop["address"]["street"] == "Groenerstraat"
    assert shop["address"]["house_nr"] == "89"
    assert shop["address"]["zipcode"] == "7898BA"
    assert shop["address"]["city"] == "Timboektoe"
