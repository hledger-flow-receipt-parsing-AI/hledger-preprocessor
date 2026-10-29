#!/usr/bin/env python3
"""Receipt labelling demo: drives the REAL ``--tui-label-receipts`` TUI.

Two drive modes, chosen at runtime:

* **Marker-driven** (preferred).  The TUI (tui-image-labeller) announces its
  focused question through an invisible focus marker
  (``TUI_LABELLER_FOCUS_MARKERS=1``).  The driver answers whatever question has
  focus from the manifest's ``{question_id: Answer}`` map, so the question
  ORDER is owned by the TUI and never assumed here.  Withdrawal flows, split
  payments, returns and the inline matching CLI all work without per-demo
  code.
* **Sequential fallback.**  For an uninstrumented TUI the legacy ordered
  filler drives ``ReceiptDemoValues``; it emits ``hp-drv`` markers itself so
  the sidecar can still be built (approximate timing).

The whole run — fixtures, answers, markers — comes from the scenario manifest
(``scenarios/<id>.yaml``); ``SCENARIO_ID`` selects it.  The same function is
used by the pytest harness (``scenarios/harness/run_scenario.py``) and by the
recording script, so the GIF shows exactly the run the tests assert on.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pexpect

from .core import (
    Colors,
    Cursor,
    Screen,
    emit_node_marker,
    get_conda_base,
    get_labels_dir,
    load_config_yaml,
)
from .display import (
    show_after_state,
    show_before_state,
    show_command,
    show_error,
)
from .key_display import show_key
from .tui_navigator import Keys, TuiNavigator

# Focus markers written by the TUI (tui_labeller.tuis.urwid.focus_markers) and
# the driver's own fallback markers.  Both are OSC strings: invisible in the
# terminal, recorded verbatim by asciinema.
FOCUS_MARKER_RE = re.compile(r"\x1b\]9999;hp-focus=([A-Za-z0-9_]+)\x07")
DRIVER_MARKER_FMT = "\x1b]9999;hp-drv={question_id}\x07"
# Invisible variant of @@NODE:<id>@@ for use WHILE urwid owns the screen
# (printing visible text there would corrupt the TUI).
HIDDEN_NODE_MARKER_FMT = "\x1b]9999;hp-node={node_id}\x07"

# Pause durations (seconds) — tuned for GIF readability.
_BETWEEN = 0.3  # between fields
_AFTER_TYPE = 0.5  # after typing a value, before advancing
_AFTER_SELECT = 0.3  # after selecting a multiple-choice option


def emit_driver_marker(*, question_id: str) -> None:
    """Fallback marker emitted by the driver when the TUI is uninstrumented."""
    sys.stdout.write(DRIVER_MARKER_FMT.format(question_id=question_id))
    sys.stdout.flush()


def emit_hidden_node_marker(*, node_id: str) -> None:
    """DAG node marker that is safe to emit while the TUI is on screen."""
    sys.stdout.write(HIDDEN_NODE_MARKER_FMT.format(node_id=node_id))
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Legacy sequential answers (fallback mode).  The manifest is the source of
# these values; see scenarios/harness/resolve.py::to_demo_values.
# ---------------------------------------------------------------------------
@dataclass
class ReceiptDemoValues:
    """Values the sequential filler types, in the TUI's default order.

    Field ids follow the TUI question ids.  Withdrawal-only and second-account
    fields are used when ``is_withdrawal`` / ``add_another_account`` are set.
    """

    date_digits: str = "202501151030"
    is_withdrawal: bool = False
    category: str = "groceries:ekoplaza"
    withdrawal_source_index: str = ""
    withdrawal_currency_index: str = ""
    withdrawal_amount: str = ""
    account_index: str = "0"
    currency_index: str = "9"  # EUR
    amount: str = "42.17"
    change: str = "0"
    add_another_account: bool = False
    atm_fee: str = "0"
    bank_fee: str = "0"
    exchange_rate: str = ""  # only asked for foreign withdrawals
    shop_index: str = "0"  # 0 = "manual address"
    shop_name: str = "Ekoplaza"
    shop_street: str = "Groenerstraat"
    shop_house_nr: str = "89"
    shop_zipcode: str = "7898BA"
    shop_city: str = "Timboektoe"
    shop_country: str = "Belgie"
    account_index_2: str = ""
    currency_index_2: str = ""
    amount_2: str = ""
    change_2: str = "0"
    subtotal: str = ""
    total_tax: str = "7.35"


# The US-2b.1 card receipt; locked to scenarios/us_2b_1.yaml by
# test/scenarios/test_scenarios.py::test_card_receipt_constant_matches_manifest.
CARD_RECEIPT = ReceiptDemoValues()


def find_newest_label_json(labels_dir: str) -> str | None:
    """Find the most recently created label JSON in the labels directory."""
    pattern = os.path.join(labels_dir, "**", "*.json")
    json_files = glob.glob(pattern, recursive=True)
    if not json_files:
        return None
    return max(json_files, key=os.path.getmtime)


def _precreate_rotation_and_crop_metadata(config_data: dict) -> None:
    """Pre-create rotation/crop metadata so ``--tui-label-receipts`` skips the
    interactive OpenCV steps (``cv2.waitKey(0)`` cannot be driven by pexpect)
    and goes straight to the TUI."""
    root_path = config_data.get("dir_paths", {}).get("root_finance_path", "")
    input_dir = os.path.join(
        root_path,
        config_data.get("dir_paths", {}).get(
            "receipt_images_input_dir", "receipt_images_input"
        ),
    )
    processed_dir = os.path.join(
        root_path,
        config_data.get("dir_paths", {}).get(
            "receipt_images_processed_dir", "receipt_images_processed"
        ),
    )
    receipt_img_cfg = config_data.get("file_names", {}).get("receipt_img", {})
    rotate_suffix = receipt_img_cfg.get("rotate", "_rotated")
    rotate_ext = receipt_img_cfg.get("rotate_ext", ".jpg")
    metadata_ext = receipt_img_cfg.get("processing_metadata_ext", ".json")

    if not os.path.isdir(input_dir):
        return
    os.makedirs(processed_dir, exist_ok=True)

    for img_file in os.listdir(input_dir):
        img_path = os.path.join(input_dir, img_file)
        if not os.path.isfile(img_path):
            continue
        stem = Path(img_file).stem
        rotated_path = os.path.join(
            processed_dir, f"{stem}{rotate_suffix}{rotate_ext}"
        )
        cropped_path = os.path.join(processed_dir, f"{stem}_cropped.jpg")
        metadata_path = os.path.join(processed_dir, f"{stem}{metadata_ext}")
        if not os.path.exists(rotated_path):
            shutil.copy(img_path, rotated_path)
        if not os.path.exists(cropped_path):
            shutil.copy(img_path, cropped_path)
        metadata = {
            "operations": [
                {"type": "rotate", "applied": True, "angle_degrees": 0},
                {
                    "type": "crop",
                    "applied": True,
                    "coordinates": {"x1": 0, "y1": 0, "x2": 300, "y2": 450},
                },
            ],
            "original_path": img_path,
            "rotated_path": rotated_path,
            "cropped_path": cropped_path,
        }
        with open(metadata_path, "w") as f:
            json.dump(metadata, f, indent=2)


# ---------------------------------------------------------------------------
# Keystroke helpers (shared by both modes)
# ---------------------------------------------------------------------------
def _fill_datetime(nav: TuiNavigator, digits: str, *, flush: bool) -> None:
    """Overwrite the pre-filled date/time digit-by-digit.

    The DateTimeQuestion auto-advances after the last digit — no Enter.
    """
    for ch in digits:
        nav.type_text(ch, char_pause=0.08, flush=flush)
    nav.pause(_AFTER_TYPE)


def _fill_text(nav: TuiNavigator, text: str, *, flush: bool) -> None:
    """Type into a text input field, then advance with Enter."""
    if text:
        nav.type_text(text, char_pause=0.06, flush=flush)
        nav.pause(_AFTER_TYPE)
    nav.press_enter(pause=_BETWEEN)


def _fill_float(nav: TuiNavigator, value: str, *, flush: bool) -> None:
    """Type a float value ("" skips an optional field), then Enter."""
    if value:
        nav.type_text(value, char_pause=0.08, flush=flush)
        nav.pause(_AFTER_TYPE)
    nav.press_enter(pause=_BETWEEN)


def _select_vertical(nav: TuiNavigator, index: str, *, flush: bool) -> None:
    """Select a vertical multiple-choice option by typing its index."""
    nav.type_text(index, char_pause=0.08, flush=flush)
    nav.pause(_AFTER_SELECT)
    nav.press_enter(pause=_BETWEEN)


def _select_horizontal_second(nav: TuiNavigator) -> None:
    """Fallback: move to the second option of a horizontal choice and Enter."""
    nav.pause(0.8)
    nav.send(Keys.RIGHT, pause=0.3)
    nav.pause(0.8)
    nav.press_enter(pause=_BETWEEN)


def _select_horizontal_first(nav: TuiNavigator) -> None:
    """Confirm the first (already-focused) option in a horizontal choice."""
    nav.press_enter(pause=_BETWEEN)


# ---------------------------------------------------------------------------
# Marker-driven mode
# ---------------------------------------------------------------------------
class FocusDriver:
    """Answer whatever question the TUI reports as focused.

    The loop is: read the focus marker, look the question id up in
    ``answers``, key the answer in, wait for the next marker.  Every wait has
    a timeout and raises — a stalled or unexpected TUI fails the run instead
    of producing a wrong recording.  Output is never flushed/discarded here,
    because the markers travel in that output.
    """

    def __init__(
        self,
        *,
        nav: TuiNavigator,
        answers: dict[str, Any],
        mismatch: dict[str, Any] | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.nav = nav
        self.answers = answers
        self.mismatch = mismatch or {}
        self.timeout = timeout
        self.answered: set = set()

    @property
    def child(self) -> pexpect.spawn:
        assert self.nav.child is not None
        return self.nav.child

    def wait_focus(self, *, timeout: float | None = None) -> str:
        """Block until the TUI announces a focused question; return its id."""
        self.child.expect(FOCUS_MARKER_RE, timeout=timeout or self.timeout)
        return str(self.child.match.group(1))

    def key_in(self, *, question_id: str, answer: Any) -> None:
        from scenarios.harness.answers import (  # local: optional dependency
            KIND_DATE,
            KIND_DONE,
            KIND_FLOAT,
            KIND_HORIZONTAL,
            KIND_TEXT,
            KIND_VERTICAL,
            horizontal_option_index,
        )

        nav = self.nav
        # Invisible "the driver now types <id>" marker: markers.py checks it
        # against the TUI's own focus markers (typing must happen while the
        # TUI focuses that very question) and the site never sees it.
        emit_driver_marker(question_id=question_id)
        if answer.kind == KIND_DATE:
            _fill_datetime(nav, answer.value, flush=False)
        elif answer.kind == KIND_TEXT:
            _fill_text(nav, answer.value, flush=False)
        elif answer.kind == KIND_FLOAT:
            _fill_float(nav, answer.value, flush=False)
        elif answer.kind == KIND_VERTICAL:
            _select_vertical(nav, answer.value, flush=False)
        elif answer.kind == KIND_HORIZONTAL:
            nav.pause(0.6)  # let the viewer see the toggle before it flips
            if len(answer.value) == 1:
                # y/n letter shortcut: selects and advances (or reconfigures).
                nav.send(answer.value, pause=_BETWEEN)
            else:
                index = horizontal_option_index(
                    question_id=question_id, value=answer.value
                )
                for _ in range(index):
                    nav.send(Keys.RIGHT, pause=0.4)
                nav.pause(0.4)
                nav.press_enter(pause=_BETWEEN)
        elif answer.kind == KIND_DONE:
            nav.pause(0.4)
            nav.press_enter(pause=_BETWEEN)
        else:
            raise ValueError(f"Unknown answer kind {answer.kind!r}")

    def drive_matching_cli(self) -> None:
        """Answer the inline matching CLI (plain ``input()`` prompts)."""
        if self.mismatch.get("node_marker"):
            # The DAG's matching-outcome node starts here (urwid is suspended,
            # but the invisible marker is still the safe choice).
            emit_hidden_node_marker(node_id=str(self.mismatch["node_marker"]))
        for step in self.mismatch.get("cli", []):
            self.child.expect(step["expect"], timeout=30)
            self.nav.pause(0.8)
            self.child.sendline(str(step["send"]))
        resume = self.mismatch.get("resume_expect")
        if resume:
            self.child.expect(resume, timeout=30)

    def run(self, *, first_focus: str) -> None:
        from scenarios.harness.answers import (
            KIND_DATE,
            KIND_DONE,
            KIND_FLOAT,
            KIND_TEXT,
        )

        question_id = first_focus
        while True:
            answer = self.answers.get(question_id)
            if answer is None:
                raise RuntimeError(
                    f"The TUI focused {question_id!r} but the manifest has no "
                    f"answer for it. Known ids: {sorted(self.answers)}"
                )
            if question_id in self.answered and answer.kind in (
                KIND_DATE,
                KIND_TEXT,
                KIND_FLOAT,
            ):
                raise RuntimeError(
                    f"The TUI re-focused {question_id!r} after it was answered;"
                    " typing again would corrupt the value"
                )
            self.key_in(question_id=question_id, answer=answer)
            self.answered.add(question_id)
            if answer.kind == KIND_DONE:
                return
            if (
                question_id == "match_choice"
                and answer.value == "Enter matching CLI"
            ):
                self.drive_matching_cli()
            question_id = self.wait_focus()


# ---------------------------------------------------------------------------
# Sequential fallback mode (uninstrumented TUI)
# ---------------------------------------------------------------------------
def _fill_receipt_fields_sequential(
    nav: TuiNavigator, vals: ReceiptDemoValues
) -> None:
    """Drive the TUI through its default question order using *vals*.

    Emits ``hp-drv`` markers (question ids) just before each field is keyed in
    so the sidecar can still be built.  No pattern waits: they used to expire
    silently after 5–10 s and were the main source of idle gaps.
    """

    def mark(question_id: str) -> None:
        emit_driver_marker(question_id=question_id)

    nav.flush_output()
    mark("date")
    _fill_datetime(nav, vals.date_digits, flush=True)
    nav.pause(0.4)

    mark("is_withdrawal")
    nav.pause(0.5)
    if vals.is_withdrawal:
        _select_horizontal_second(nav)  # "y" (second option)
    else:
        _select_horizontal_first(nav)  # "n" (first option)
    nav.flush_output()
    nav.pause(0.8)
    nav.flush_output()

    if vals.is_withdrawal:
        mark("withdrawal_source")
        _select_vertical(nav, vals.withdrawal_source_index, flush=True)
        mark("withdrawal_currency")
        _select_vertical(nav, vals.withdrawal_currency_index, flush=True)
        mark("withdrawal_amount")
        _fill_float(nav, vals.withdrawal_amount, flush=True)
        mark("bank_account")
        _select_vertical(nav, vals.account_index, flush=True)
        mark("currency")
        _select_vertical(nav, vals.currency_index, flush=True)
        mark("change")
        _fill_float(nav, vals.change, flush=True)
    else:
        mark("category")
        _fill_text(nav, vals.category, flush=True)
        mark("bank_account")
        _select_vertical(nav, vals.account_index, flush=True)
        mark("currency")
        _select_vertical(nav, vals.currency_index, flush=True)
        mark("amount")
        _fill_float(nav, vals.amount, flush=True)
        mark("change")
        _fill_float(nav, vals.change, flush=True)
    nav.flush_output()

    nav.pause(0.4)
    mark("add_another")
    if vals.add_another_account:
        _select_horizontal_second(nav)  # "y"
        nav.flush_output()
        nav.pause(0.8)
        mark("bank_account_2")
        _select_vertical(nav, vals.account_index_2, flush=True)
        mark("currency_2")
        _select_vertical(nav, vals.currency_index_2, flush=True)
        mark("amount_2")
        _fill_float(nav, vals.amount_2, flush=True)
        mark("change_2")
        _fill_float(nav, vals.change_2, flush=True)
        nav.pause(0.4)
        mark("add_another_2")
        _select_horizontal_first(nav)  # "n"
    else:
        _select_horizontal_first(nav)  # "n"
    nav.flush_output()
    nav.pause(0.8)

    if vals.is_withdrawal:
        mark("atm_fee")
        _fill_float(nav, vals.atm_fee, flush=True)
        mark("bank_fee")
        _fill_float(nav, vals.bank_fee, flush=True)
        if vals.exchange_rate:
            mark("exchange_rate")
            _fill_float(nav, vals.exchange_rate, flush=True)

    mark("address_selector")
    _select_vertical(nav, vals.shop_index, flush=True)
    nav.flush_output()
    nav.pause(0.5)

    if vals.shop_index == "0":
        for question_id, value in (
            ("shop_name", vals.shop_name),
            ("shop_street", vals.shop_street),
            ("shop_house_nr", vals.shop_house_nr),
            ("shop_zipcode", vals.shop_zipcode),
            ("shop_city", vals.shop_city),
            ("shop_country", vals.shop_country),
        ):
            mark(question_id)
            _fill_text(nav, value, flush=True)
            nav.flush_output()

    mark("subtotal")
    _fill_float(nav, vals.subtotal, flush=True)
    mark("total_tax")
    _fill_float(nav, vals.total_tax, flush=True)
    nav.flush_output()
    mark("done")
    _select_horizontal_first(nav)
    nav.flush_output()


# ---------------------------------------------------------------------------
# Main demo runner
# ---------------------------------------------------------------------------
def _spawn_command(config_path: str) -> str:
    """Launch via conda when present (local recording), else directly."""
    run_cli = (
        f"hledger_preprocessor --config {config_path} --tui-label-receipts"
    )
    conda_base = get_conda_base()
    if conda_base and not os.environ.get("HLEDGER_SCENARIO_DIRECT_LAUNCH"):
        conda_env = os.environ.get(
            "HLEDGER_PREPROCESSOR_CONDA_ENV", "hledger_preprocessor"
        )
        return (
            f"bash -c 'source {conda_base}/etc/profile.d/conda.sh && "
            f"conda activate {conda_env} && {run_cli}'"
        )
    return f"bash -c '{run_cli}'"


def run_label_receipt_demo(
    config_path: str,
    receipt: ReceiptDemoValues = CARD_RECEIPT,
    *,
    answers: dict[str, Any] | None = None,
    mismatch: dict[str, Any] | None = None,
    marker_img: str = "img_ekoplaza_card",
    marker_nolbl: str = "nolbl_ekoplaza_card_eur",
    marker_tui: str = "tui_ekoplaza_card_eur",
    marker_lbl: str = "lbl_ekoplaza_card_eur",
    keep_image: str | None = None,
    after_state_field: str = ".receipt_category",
) -> str | None:
    """Label one unlabelled receipt with the real TUI; return the label path.

    *answers* (from ``scenarios.harness.answers.to_answers``) enables the
    marker-driven mode; *receipt* is the sequential fallback.  Returns ``None``
    — after printing a visible error — when the run produced no label, so the
    caller can fail instead of recording a success message over nothing.
    """
    config_data = load_config_yaml(config_path)
    labels_dir = get_labels_dir(config_data)
    root_path = config_data.get("dir_paths", {}).get("root_finance_path", "")
    input_dir = os.path.join(
        root_path,
        config_data.get("dir_paths", {}).get(
            "receipt_images_input_dir", "receipt_images_input"
        ),
    )

    # The receipt must be unlabelled, and there must be exactly one image so
    # the TUI labels one receipt.
    if os.path.isdir(labels_dir):
        for label_json in glob.glob(
            os.path.join(labels_dir, "**", "*.json"), recursive=True
        ):
            os.remove(label_json)
    if os.path.isdir(input_dir):
        images = sorted(
            f
            for f in os.listdir(input_dir)
            if os.path.isfile(os.path.join(input_dir, f))
        )
        to_remove = (
            [f for f in images if keep_image not in f]
            if keep_image
            else images[1:]
        )
        for extra in to_remove:
            os.remove(os.path.join(input_dir, extra))
    _precreate_rotation_and_crop_metadata(config_data)

    # ── Before state ────────────────────────────────────────────────────
    temp_dir = tempfile.mkdtemp()
    before_file = os.path.join(temp_dir, "before_edit_receipt.json")
    after_file = os.path.join(temp_dir, "after_edit_receipt.json")
    with open(before_file, "w") as f:
        json.dump({}, f)

    emit_node_marker(marker_img)
    show_before_state(before_file, after_file, jq_field=after_state_field)
    emit_node_marker(marker_nolbl)

    Screen.clear()
    time.sleep(0.2)
    show_command(
        f"hledger_preprocessor --config {config_path} --tui-label-receipts",
        conda_env="hledger_preprocessor" if get_conda_base() else None,
    )
    show_key("\r", rows=50, cols=120)
    time.sleep(0.5)

    nav = TuiNavigator(
        _spawn_command(config_path), dimensions=(50, 120), timeout=60
    )
    mode = "none"
    try:
        nav.spawn()
        Cursor.hide()
        if not nav.wait_for("Can you see", timeout=40, silent=True):
            show_error("The TUI did not start (no image prompt within 40 s)")
            return None
        nav.pause(0.5)
        nav.press_enter()
        Cursor.show()
        Cursor.set_style(Cursor.BLINKING_BLOCK)

        first_focus: str | None = None
        if answers is not None:
            driver = FocusDriver(nav=nav, answers=answers, mismatch=mismatch)
            try:
                first_focus = driver.wait_focus(timeout=25)
            except pexpect.TIMEOUT:
                first_focus = None
        emit_hidden_node_marker(node_id=marker_tui)
        if first_focus is not None:
            mode = "focus-markers"
            driver.run(first_focus=first_focus)
        else:
            mode = "sequential"
            nav.wait_for("Select Shop Address", timeout=15, silent=True)
            nav.flush_output()
            nav.pause(0.8)
            _fill_receipt_fields_sequential(nav, receipt)

        nav.pause(0.5)
        if not nav.wait_for_exit(timeout=15):
            nav.terminate()
    finally:
        Cursor.show()
        nav.clear_key_display()
        # matplotlib/tkinter threads can keep the child alive; kill the group.
        if nav.child is not None:
            try:
                os.killpg(os.getpgid(nav.child.pid), signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass
            try:
                nav.child.close(force=True)
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass

    # ── After state ─────────────────────────────────────────────────────
    nav.pause(0.3)
    new_label_path = find_newest_label_json(labels_dir)
    emit_node_marker(marker_lbl)
    Screen.clear()
    nav.pause(0.2)
    if not (new_label_path and os.path.isfile(new_label_path)):
        show_error(
            "No receipt label was produced — the TUI did not finish "
            f"(drive mode: {mode})"
        )
        shutil.rmtree(temp_dir, ignore_errors=True)
        return None
    shutil.copy(new_label_path, after_file)
    show_after_state(before_file, after_file, jq_field=after_state_field)
    print(f"{Colors.GRAY}  drive mode: {mode}{Colors.RESET}")
    shutil.rmtree(temp_dir, ignore_errors=True)
    return new_label_path


# Old name kept for scripts that still call it.
run_edit_receipt_demo = run_label_receipt_demo


def scenario_context(
    *, scenario_id: str, config_path: str
) -> tuple[dict[str, Any], ReceiptDemoValues, dict[str, Any], dict[str, Any]]:
    """(answers, demo_values, recording block, manifest data) for a scenario."""
    repo_root = str(Path(__file__).resolve().parent.parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from scenarios.harness import load_manifest
    from scenarios.harness.answers import to_answers
    from scenarios.harness.resolve import to_demo_values

    manifest = load_manifest(scenario_id)
    return (
        to_answers(manifest=manifest, config_path=config_path),
        to_demo_values(manifest, config_path),
        manifest.data.get("recording", {}),
        manifest.data,
    )


def main() -> int:
    """Record one scenario's TUI run (``SCENARIO_ID``, default US-2b.1)."""
    config_path = os.environ.get("CONFIG_FILEPATH")
    if not config_path:
        print(
            f"{Colors.BOLD_RED}Error: CONFIG_FILEPATH environment variable not"
            f" set{Colors.RESET}"
        )
        return 2
    scenario_id = os.environ.get("SCENARIO_ID", "US-2b.1")
    answers, demo_values, recording, data = scenario_context(
        scenario_id=scenario_id, config_path=config_path
    )
    script = data.get("script", {})
    markers = recording.get("node_markers", {})
    mismatch = dict(script.get("mismatch") or {})
    if mismatch and markers.get("match_cli"):
        mismatch["node_marker"] = markers["match_cli"]
    label_path = run_label_receipt_demo(
        config_path,
        demo_values,
        answers=answers,
        mismatch=mismatch or None,
        marker_img=markers.get("img", "img_ekoplaza_card"),
        marker_nolbl=markers.get("nolbl", "nolbl_ekoplaza_card_eur"),
        marker_tui=recording.get("tui_node", "tui_ekoplaza_card_eur"),
        marker_lbl=markers.get("lbl", "lbl_ekoplaza_card_eur"),
        keep_image=data.get("fixtures", {}).get("receipt_image_stem"),
        after_state_field=recording.get(
            "after_state_field", ".receipt_category"
        ),
    )
    return 0 if label_path else 1


if __name__ == "__main__":
    exit_code = main()
    # Force exit: matplotlib/tkinter GUI threads keep the process alive
    # after the demo completes, preventing asciinema from finishing.
    os._exit(exit_code)
