"""``hledger_preprocessor --categorise-transactions`` in a real terminal:
one uncategorised merchant, one category typed, one rule saved, and the
categorisation check passes afterwards.  Invented data only."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hledger_preprocessor.categorisation.rule_based.demo_rules import (
    write_demo_rules_for_root,
)

pexpect = pytest.importorskip("pexpect")
# The screen lives in tui-image-labeller.
pytest.importorskip("tui_labeller.tuis.urwid.transactions.categorise_app")


def _root(temp_finance_root, tmp_path: Path) -> Path:
    root = tmp_path / "finance_tui"
    root.mkdir()
    config = yaml.safe_load(temp_finance_root["config_path"].read_text())
    config["dir_paths"]["root_finance_path"] = str(root)
    (root / "config.yaml").write_text(yaml.safe_dump(config))
    for d in [
        "receipt_images_input",
        "receipt_images_processed",
        "receipt_images",
        "receipt_labels",
        "hledger_plots",
        "start_pos",
    ]:
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "categories.yaml").write_text(
        (temp_finance_root["root"] / "categories.yaml").read_text()
    )
    write_demo_rules_for_root(root_dir=str(root))
    (root / "start_pos" / "2024_complete.journal").write_text(
        "2024/01/01 Opening\n    Assets  EUR 1000\n    Equity\n"
    )
    (root / "triodos_2025.csv").write_text(
        "15-01-2025,NL123,-42.17,debit,Ekoplaza,NL456,IC,"
        "groceries:ekoplaza,1000.00\n"
        "20-02-2025,NL123,-9.99,debit,Voorbeeld Winkel,NL789,IC,"
        "pas 12,990.01\n"
        "21-02-2025,NL123,-4.50,debit,Voorbeeld Winkel,NL789,IC,"
        "pas 13,985.51\n"
    )
    return root


def _env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    env.update({"HOME": str(home), "TERM": "xterm-256color", "LANG": "C.UTF-8"})
    return env


def test_one_rule_from_the_terminal(temp_finance_root, tmp_path: Path) -> None:
    root = _root(temp_finance_root, tmp_path)
    command = (
        f"cd {root} && {sys.executable} -m hledger_preprocessor"
        " --config config.yaml --categorise-transactions"
    )
    child = pexpect.spawn(
        "bash",
        ["-c", command],
        env=_env(tmp_path),
        dimensions=(40, 120),
        timeout=60,
    )
    try:
        child.expect(re.escape("Categorise transactions").encode(), timeout=60)
        child.expect(re.escape("Voorbeeld Winkel").encode(), timeout=30)
        child.expect(re.escape("2 uncategorised row(s)").encode(), timeout=30)
        child.send("groceries:supermarket")
        child.send("\r")
        child.expect(re.escape("rule(s) added").encode(), timeout=30)
        output = (child.before + child.after).decode(errors="replace")
        child.expect(pexpect.EOF, timeout=30)
        output += child.before.decode(errors="replace")
    finally:
        child.close()
    assert "1 rule(s) added" in output
    assert "run the pipeline" in output

    rules = yaml.safe_load((root / "categorisation_rules.yaml").read_text())
    added = [r for r in rules["rules"] if r["source"] == "tui"]
    assert len(added) == 1
    assert added[0]["target"] == "groceries:supermarket"
    assert added[0]["match"] == [
        {"field": "payee", "op": "contains", "value": "Voorbeeld Winkel"}
    ]

    check = subprocess.run(
        [
            sys.executable,
            "-m",
            "hledger_preprocessor",
            "--config",
            "config.yaml",
            "--check-categorisation",
        ],
        cwd=str(root),
        env=_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert check.returncode == 0, check.stdout[-2000:] + check.stderr[-2000:]
    assert "exactly one rule" in check.stdout


def test_the_red_banner_and_an_and_condition_in_a_real_terminal(
    temp_finance_root, tmp_path: Path
) -> None:
    """↓ goes into the rows; ← from the value reaches the op and its
    dropdown.  A rule that reaches into a row another rule covers gets the
    red NOT ONE-HOT banner with both ways out (and Alt+w in the bottom
    bar); Alt+g asks a category for the other rule's rows (Esc stops
    asking); an ``and`` condition (+ at the end of the line) narrows the
    rule back to one-hot, and Alt+u takes that typing back.  Esc quits
    without saving."""
    pyte = pytest.importorskip("pyte")
    root = _root(temp_finance_root, tmp_path)
    before = (root / "categorisation_rules.yaml").read_text()
    command = (
        f"cd {root} && {sys.executable} -m hledger_preprocessor"
        " --config config.yaml --categorise-transactions"
    )
    child = pexpect.spawn(
        "bash",
        ["-c", command],
        env=_env(tmp_path),
        dimensions=(40, 120),
        timeout=60,
    )
    screen = pyte.Screen(120, 40)
    stream = pyte.ByteStream(screen)

    def wait_for(text: str, timeout: float = 30) -> str:
        """Feed the terminal output to the screen until *text* is on it."""
        import time

        end = time.time() + timeout
        while time.time() < end:
            try:
                stream.feed(child.read_nonblocking(65536, timeout=0.5))
            except pexpect.TIMEOUT:
                pass
            shown = "\n".join(screen.display)
            if text in shown:
                return shown
        raise AssertionError(f"{text!r} not on screen:\n" + shown)

    try:
        shown = wait_for("Takes 2 uncategorised row(s)", timeout=60)
        assert "Alt+w" not in shown  # no conflict: not in the bottom bar
        child.send("\x1b[B")  # ↓: from the category into the rows
        child.send("\x1b[Z")  # Shift+Tab: from the rows to the category
        child.send("\x1b[Z")  # Shift+Tab: to the rule
        child.send("\x1b[H")  # Home, then ←: onto the op, its dropdown
        child.send("\x1b[D")
        wait_for("starts_with")
        child.send("\r")  # Enter: back to the value
        child.send("\x1b[F")  # End
        wait_for("Rule:     expense where")
        child.send("\x7f" * len("Voorbeeld Winkel") + "e")
        shown = wait_for("NOT ONE-HOT")
        assert "1 row(s) would get 2 rules" in shown
        assert "Other rule #1 expense where text contains 'ekoplaza'" in shown
        assert "Alt+w: the white rows" in shown
        assert "Alt+y: the white-yellow rows" in shown
        # Now in the bottom bar too (which may wrap on a narrow terminal).
        assert "Alt+w this rule wins" in " ".join(shown.split())
        assert "this rule: payee 'Ekoplaza' contains 'e'" in shown
        child.send("\x1bg")  # Alt+g: another category for rule #1's rows
        wait_for("Category for #1")
        child.send("\x1b")  # Esc stops asking
        wait_for("Alt+g: give the rows of #1")
        child.send("\x1b[C")  # →: past the end of the value; − is grey
        child.send("\r")  # Enter on +: an 'and' condition
        wait_for("and ‹text› ‹contains›")
        child.send("pas")
        shown = wait_for("✓ one-hot")
        assert "NOT ONE-HOT" not in shown
        child.send("\x1bu")  # Alt+u: the typing is taken back
        shown = wait_for("Undone: typing in the rule")
        assert "NOT ONE-HOT" in shown
        child.send("\x1b")  # Esc quits
        child.expect(pexpect.EOF, timeout=30)
    finally:
        child.close()
    assert (root / "categorisation_rules.yaml").read_text() == before


def test_a_category_one_letter_off_and_collapsing_spellings(
    temp_finance_root, tmp_path: Path
) -> None:
    """A second spelling of groceries in categories.yaml (grocries).  Typing
    grocries:supermarket shows the existing groceries:supermarket one letter
    off and asks to collapse the two spellings; Enter names it in the
    status; Alt+m lists them, Enter collapses into groceries (its
    sub-category comes along, the field follows).  In Alt+n's tree a
    category being added is highlighted where it will be.  Enter saves."""
    pyte = pytest.importorskip("pyte")
    root = _root(temp_finance_root, tmp_path)
    categories = yaml.safe_load((root / "categories.yaml").read_text())
    categories["grocries"] = {"winkel": {}}
    (root / "categories.yaml").write_text(yaml.safe_dump(categories))
    command = (
        f"cd {root} && {sys.executable} -m hledger_preprocessor"
        " --config config.yaml --categorise-transactions"
    )
    child = pexpect.spawn(
        "bash",
        ["-c", command],
        env=_env(tmp_path),
        dimensions=(40, 160),
        timeout=60,
    )
    screen = pyte.Screen(160, 40)
    stream = pyte.ByteStream(screen)

    def wait_for(text: str, timeout: float = 30) -> str:
        import time

        end = time.time() + timeout
        while time.time() < end:
            try:
                stream.feed(child.read_nonblocking(65536, timeout=0.5))
            except pexpect.TIMEOUT:
                pass
            shown = "\n".join(screen.display)
            if text in shown:
                return shown
        raise AssertionError(f"{text!r} not on screen:\n" + shown)

    try:
        wait_for("Takes 2 uncategorised row(s)", timeout=60)
        child.send("grocries:supermarket")
        shown = wait_for("one letter off what you typed: grocries")
        assert "  groceries:supermarket   one letter off" in shown
        assert "Both groceries and grocries exist, one letter apart." in shown
        assert "Alt+m collapse spellings" in shown
        child.send("\r")
        shown = wait_for("Unknown category 'grocries:supermarket'")
        assert "it exists: groceries:supermarket (↓ fills it in)" in shown
        child.send("\x1bm")  # Alt+m
        shown = wait_for("Pick the one that stays")
        # Most used first: the demo rules give groceries rows.
        assert re.search(r" ▸ groceries   \d+ rule\(s\), \d+ row\(s\)", shown)
        assert "   grocries    no rule" in shown
        child.send("\r")
        shown = wait_for("Collapsed grocries into groceries")
        assert "Category: groceries:supermarket" in shown
        assert "Collapse into 1 option?" not in shown
        child.send("\x1bn")  # Alt+n: the tree, on groceries:supermarket
        wait_for("n new child here")
        child.send("nklok")  # n: add under supermarket, then the name
        shown = wait_for("Enter create   Esc stop adding")
        assert "Add under" not in shown
        lines = shown.splitlines()
        at = next(i for i, line in enumerate(lines) if line.strip() == "klok")
        column = lines[at].index("klok")
        assert screen.buffer[at][column].bg != "default"  # highlighted
        winkel = next(i for i, line in enumerate(lines) if "winkel" in line)
        assert (
            screen.buffer[winkel][lines[winkel].index("winkel")].bg == "default"
        )
        child.send("\x1b")  # Esc: stop adding
        wait_for("n new child here")
        child.send("\x1b")  # Esc: back to the rule
        wait_for("Category: groceries:supermarket")
        child.send("\r")  # saves the rule: the last group, the screen ends
        child.expect(pexpect.EOF, timeout=30)
    finally:
        child.close()
    on_disk = yaml.safe_load((root / "categories.yaml").read_text())
    assert "grocries" not in on_disk
    assert on_disk["groceries"]["winkel"] == {}
    assert "klok" not in on_disk["groceries"]["supermarket"]
    rules = yaml.safe_load((root / "categorisation_rules.yaml").read_text())
    added = [r for r in rules["rules"] if r["source"] == "tui"]
    assert [r["target"] for r in added] == ["groceries:supermarket"]
