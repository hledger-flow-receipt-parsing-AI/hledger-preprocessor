"""Locally trained models put their suggestions into the real labelling TUI.

One real end-to-end run on invented data only:

  1. the US-2b.1 scenario root is materialised (one unlabelled receipt);
  2. sixteen invented labelled receipts are added, rendered by the scenario's
     own receipt renderer;
  3. ``hledger_preprocessor --train`` trains hledger-ai's models on them
     (real OCR, real training);
  4. the real ``--tui-label-receipts`` TUI is driven over a PTY: every
     question must show the right suggestion in its AI panel and start with
     it filled in, so the receipt is labelled with Enter alone (a wrong
     guess would be typed over; Alt+a, Alt+b, ... take the n-th suggestion
     and Alt+u the first).

The suggestion engine lives in hledger-ai and the widgets in
tui-image-labeller; this test is here because the scenario harness is.
The home directory is replaced, so nothing touches the real ``~/.hledger-ai``.
"""

import copy
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_missing = [
    name
    for name in ("pexpect", "pyte", "tui_labeller", "hledger_ai", "rapidocr")
    if importlib.util.find_spec(name) is None
]
if not shutil.which("hledger"):
    _missing.append("hledger")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(bool(_missing), reason=f"missing: {_missing}"),
    pytest.mark.skipif(
        bool(os.environ.get("CI"))
        and not os.environ.get("SCENARIO_FORCE_REAL_RUN"),
        reason="real PTY-driven TUI run; local only",
    ),
]

FOCUS = re.compile(rb"\x1b\]9999;hp-focus=([A-Za-z0-9_]+)\x07")
ENTER = "\r"  # accepts what is filled in: the best suggestion
EKOPLAZA = "Ekoplaza: Groenerstraat, 89, 7898BA, Timboektoe, Belgie"


def _seed_labelled_receipts(*, root: Path, count: int) -> None:
    """Invented history: card payments at the scenario's shop and cash
    payments at a bike repair shop, each with a rendered receipt photo."""
    from gifs.automation.receipt_renderer import render, view_from_label

    record = (
        REPO_ROOT / "scenarios" / "_runs" / "us_2b_1.run.json"
    ).read_text()
    template: Dict[str, Any] = json.loads(record.replace("<ROOT>", str(root)))[
        "label"
    ]
    for index in range(count):
        label = copy.deepcopy(template)
        day, hour, minute = index % 13 + 1, 9 + index % 9, 7 * index % 60
        moment = f"2025-01-{day:02d}T{hour:02d}:{minute:02d}:00"
        paid = round(11.35 + 3.17 * index, 2)
        transaction = label["net_bought_items"]["account_transactions"][0]
        if index % 2 == 1:  # a bike repair at another shop
            label["receipt_category"] = "repairs:bike"
            label["net_bought_items"]["description"] = "repairs:bike"
            label["shop_identifier"]["name"] = "Fietsenmaker Jansen"
            label["shop_identifier"]["address"].update(
                {"street": "Spaakweg", "house_nr": "4", "zipcode": "1234AB"}
            )
        # Cash at either shop: the shop must not give the payment away, so
        # the account can only be told from the receipt's payment lines.
        if index % 3 == 2:
            transaction["account"].update(
                {"bank": "wallet", "account_type": "physical"}
            )
            transaction["tendered_amount_out"] = 100.0
            transaction["change_returned"] = round(100.0 - paid, 2)
        else:
            transaction["tendered_amount_out"] = paid
            transaction["change_returned"] = 0.0
        label["total_tax"] = round(paid * 0.21 / 1.21, 2)
        for holder in (label, label["net_bought_items"], transaction):
            holder["the_date"] = moment
        stem = f"history_{index:02d}"
        raw = root / "receipt_images_input" / f"{stem}.jpg"
        label["raw_img_filepaths"] = [str(raw)]
        label.pop("raw_img_filepath", None)
        image, _ = render(view=view_from_label(label=label))
        image.convert("RGB").save(raw, "JPEG")
        image.convert("RGB").save(
            root / "receipt_images_processed" / f"{stem}_cropped.jpg", "JPEG"
        )
        folder = root / "receipt_labels" / stem
        folder.mkdir(parents=True)
        (folder / "receipt_image_to_obj_label.json").write_text(
            json.dumps(label, indent=4)
        )


class Tui:
    """The real labeller on a PTY, with its screen kept in a pyte terminal."""

    def __init__(self, *, command: str, env: Dict[str, str]) -> None:
        import pexpect
        import pyte

        self.child = pexpect.spawn(
            "bash", ["-c", command], env=env, dimensions=(50, 120), timeout=90
        )
        self.output = io.BytesIO()  # everything the TUI wrote
        self.child.logfile_read = self.output
        self.screen = pyte.Screen(120, 50)
        self.stream = pyte.ByteStream(self.screen)

    def screen_switches(self) -> int:
        """How often the TUI took over the terminal (alternate screen)."""
        return self.output.getvalue().count(b"\x1b[?1049h")

    def _feed_consumed(self) -> None:
        for chunk in (self.child.before, self.child.after):
            if isinstance(chunk, bytes):
                self.stream.feed(chunk)

    def expect_text(self, text: str, *, timeout: float = 90) -> None:
        self.child.expect(re.escape(text).encode(), timeout=timeout)
        self._feed_consumed()

    def wait_focus(self, question_id: str, *, timeout: float = 40) -> str:
        """Wait until the TUI focuses *question_id*; return the screen."""
        deadline = time.monotonic() + timeout
        while True:
            self.child.expect(
                FOCUS, timeout=max(deadline - time.monotonic(), 1)
            )
            focused = self.child.match.group(1).decode()
            self._feed_consumed()
            if focused == question_id:
                break
        return self.settle()

    def settle(self, *, seconds: float = 1.0) -> str:
        """Let the screen finish drawing; return its text."""
        import pexpect

        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                self.stream.feed(
                    self.child.read_nonblocking(65536, timeout=0.2)
                )
            except pexpect.TIMEOUT:
                continue
            except pexpect.EOF:
                break
        return "\n".join(self.screen.display)

    def send(self, keys: str) -> None:
        self.child.send(keys)

    def close(self) -> None:
        self.child.close(force=True)


def _questions(screen: str) -> str:
    """The question area of the screen: every row left of the side panel
    (which starts at the column of its "Navigation" header)."""
    rows = screen.splitlines()
    column = min(row.index("Navigation") for row in rows if "Navigation" in row)
    return "\n".join(row[:column] for row in rows)


def _suggested(screen: str) -> List[str]:
    """The lines of the "AI suggestions" panel."""
    lines = [line.split("AI suggestions", 1) for line in screen.splitlines()]
    start = next(i for i, parts in enumerate(lines) if len(parts) == 2)
    column = screen.splitlines()[start].index("AI suggestions")
    panel = []
    for line in screen.splitlines()[start + 1 :]:
        cell = line[column:].strip()
        if not cell or set(cell) <= {"─"}:
            break
        panel.append(cell)
    return panel


def test_trained_models_fill_the_real_labelling_tui(tmp_path: Path) -> None:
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

    # 1. Train through the usual entry point.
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
    assert "rapidocr-linear: trained" in trained.stdout

    # 2. Label the scenario's receipt with the real TUI.
    tui = Tui(
        command=(
            f"cd {root} && hledger_preprocessor --config {paths['config']}"
            " --tui-label-receipts"
        ),
        env=env,
    )
    seen: Dict[str, List[str]] = {}
    try:
        tui.expect_text("Can you see")
        tui.send("\r")

        screen = tui.wait_focus("date")
        seen["date"] = _suggested(screen)
        # The date field starts at the suggested date, not at today.
        assert "2025-01-15 10:30" in _questions(screen)
        tui.send(ENTER)

        tui.wait_focus("is_withdrawal")
        tui.send(ENTER)  # "n" is filled in

        for question_id in (
            "category",
            "bank_account",
            "currency",
            "amount",
            "change",
        ):
            screen = tui.wait_focus(question_id)
            seen[question_id] = _suggested(screen)
            # Confidence and source are in the AI panel only, not behind
            # the choices of the lists.
            assert "ST-" not in screen, screen
            tui.send(ENTER)  # the best suggestion is already filled in

        # The typed fields show their guess before anything is pressed.
        assert "groceries:ekoplaza" in _questions(screen)
        assert "42.17" in _questions(screen)

        tui.wait_focus("add_another")
        tui.send("n")

        seen["address_selector"] = _suggested(
            tui.wait_focus("address_selector")
        )
        tui.send(ENTER)

        tui.wait_focus("subtotal")
        tui.send(ENTER)  # optional, nothing printed to learn from

        screen = tui.wait_focus("total_tax")
        seen["total_tax"] = _suggested(screen)
        assert "7.35" in _questions(screen)
        tui.send(ENTER)

        tui.wait_focus("done")
        tui.send(ENTER)
        tui.child.expect("Saved manual label", timeout=60)
    finally:
        tui.close()

    # Reconfigurations (withdrawal, category, account, address) rebuild the
    # questionnaire; the TUI must stay on screen through them, not flash the
    # shell in between.
    assert tui.screen_switches() == 1

    def best(question_id: str) -> str:
        first = seen[question_id][0]
        assert first.startswith("Alt+a  "), first
        return re.sub(r" \(\d+%\)$", "", first[len("Alt+a  ") :])

    assert best("date") == "2025-01-15 10:30"
    assert best("category") == "groceries:ekoplaza"
    assert best("bank_account").endswith(": at:triodos:checking")
    assert best("currency").endswith(": EUR")
    assert best("amount") == "42.17"
    assert seen["amount"][1].startswith("Alt+b  "), seen["amount"]
    assert best("change") == "0.00"
    # The narrow side panel wraps the long address over two lines.
    assert " ".join(seen["address_selector"]).startswith(
        f"Alt+a  1: {EKOPLAZA} ("
    )
    assert best("total_tax") == "7.35"
    assert all(
        re.search(r"\(\d+%\)", " ".join(lines)) for lines in seen.values()
    )

    # 3. The label written by the real run holds exactly what was accepted.
    labels = [
        json.loads(path.read_text())
        for path in (root / "receipt_labels").glob(
            "*/receipt_image_to_obj_label.json"
        )
        if not path.parent.name.startswith("history_")
    ]
    assert len(labels) == 1
    label = labels[0]
    transaction = label["net_bought_items"]["account_transactions"][0]
    assert label["the_date"] == "2025-01-15T10:30:00"
    assert label["receipt_category"] == "groceries:ekoplaza"
    assert transaction["account"]["bank"] == "triodos"
    assert transaction["tendered_amount_out"] == 42.17
    assert transaction["change_returned"] == 0.0
    assert label["shop_identifier"]["name"] == "Ekoplaza"
    assert label["shop_identifier"]["address"]["zipcode"] == "7898BA"
    assert label["total_tax"] == 7.35

    # 4. Field timings were recorded without the answers (SP-4).
    timings = list(
        (home / ".hledger-ai").glob("*/feedback/field_timings.jsonl")
    )
    assert len(timings) == 1
    events = [json.loads(line) for line in timings[0].read_text().splitlines()]
    assert {"reached", "entered"} <= {event["event"] for event in events}
    assert "groceries" not in timings[0].read_text()
