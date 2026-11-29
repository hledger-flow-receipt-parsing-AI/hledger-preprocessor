"""``--tag-backlog`` end to end in the real program:

  1. the card receipt (one line with its bank row) lies in the days of an
     event of tags.yaml: "e" lists that event first, Enter puts the line in
     it, into the receipt's label;
  2. the bank row without receipt gets a known tag ("t", Enter), is made
     unfollowable ("f"), gets a new tag ("t", new, its name) and a new
     event made in the form under the list ("e", new, name and dates):
     into transaction_tags.yaml and tags.yaml;
  3. the list shows all of it on the lines: the event's bar and name, the
     tags, the eye and the receipt; a real Ctrl+F searches in the bar above
     the list, Alt+←/→ select a column and Shift+→ makes it wider, which
     is remembered;
  4. the pipeline puts all of it into the journal: hledger finds the
     receipt's bank row by the event and the other row by its tags and its
     event, untraceable.

The US-2b.1 scenario with the label its real labeller run wrote
(scenarios/_runs), one extra bank row, invented tags; no dashboard (a stub
hledger_plot) and the home directory is replaced.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

# pytestmark gives this test the same marks: slow, local only, real tools.
from .test_ai_suggestions_real_tui import pytestmark  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
ESC, CTRL_F = "\x1b", "\x06"
UP, DOWN = "\x1b[A", "\x1b[B"
ALT_LEFT, SHIFT_RIGHT = "\x1b[1;3D", "\x1b[1;2C"
BACKSPACE = "\x7f"
EXTRA_ROW = (
    "20-02-2025,NL79 TRIO 0379 2834 09,-9.99,debit,Voorbeeld Winkel,NL789,IC,"
    "pas 12,990.01"
)
TAGS_YAML = """\
winter-market:
  description: Three days at the winter market
  short: market
  from: 2025-01-14
  to: 2025-01-16
garden-shed:
  description: Wood for the shed
"""


def _finance_root(tmp_path: Path) -> tuple[Path, str]:
    import yaml

    from scenarios.harness.manifest import load_manifest
    from scenarios.harness.materialize import materialize

    root = tmp_path / "finance"
    paths = materialize(load_manifest("US-2b.1"), str(root))
    run = json.loads(
        (REPO / "scenarios" / "_runs" / "us_2b_1.run.json").read_text()
    )
    label = json.loads(json.dumps(run["label"]).replace("<ROOT>", str(root)))
    folder = root / "receipt_labels" / "label-of-the-real-run"
    folder.mkdir(parents=True)
    (folder / "receipt_image_to_obj_label.json").write_text(
        json.dumps(label, indent=4)
    )
    csv_path = Path(paths["csv"])
    csv_path.write_text(
        csv_path.read_text().rstrip("\n") + "\n" + EXTRA_ROW + "\n"
    )
    rules_path = root / "categorisation_rules.yaml"
    rules = yaml.safe_load(rules_path.read_text())
    rules["rules"].append(
        {
            "id": max(r["id"] for r in rules["rules"]) + 1,
            "direction": "debit",
            "match": [
                {
                    "field": "payee",
                    "op": "contains",
                    "value": "Voorbeeld Winkel",
                }
            ],
            "target": "groceries:supermarket",
            "source": "manual",
            "created": "2026-01-01",
        }
    )
    rules_path.write_text(yaml.safe_dump(rules, sort_keys=False))
    (root / "tags.yaml").write_text(TAGS_YAML)
    return root, paths["config"]


def nav_pause(child) -> None:
    """Let the program finish drawing (urwid draws after each key)."""
    import pexpect

    try:
        child.expect("\x00never\x00", timeout=0.8)
    except pexpect.TIMEOUT:
        pass


def _env(*, home: Path, stub_dir: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    env_bin = Path(sys.executable).parent
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{stub_dir}{os.pathsep}{env_bin}{os.pathsep}{env['PATH']}",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "MPLBACKEND": "Agg",
        }
    )
    return env


def test_event_and_bank_row_tags_reach_the_journal(tmp_path: Path) -> None:
    import pexpect
    import pyte
    import yaml

    home, stub_dir = tmp_path / "home", tmp_path / "stubs"
    home.mkdir()
    stub_dir.mkdir()
    stub = stub_dir / "hledger_plot"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    root, config_path = _finance_root(tmp_path)
    env = _env(home=home, stub_dir=stub_dir)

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
        timeout=60,
    )
    screen = pyte.Screen(160, 40)
    stream = pyte.ByteStream(screen)

    class _Screen:
        def write(self, data: bytes) -> None:
            stream.feed(data)

        def flush(self) -> None:
            pass

    child.logfile_read = _Screen()

    def shown() -> str:
        return "\n".join(screen.display)

    def see(wanted: str, *, seconds: int = 30) -> None:
        """Wait until the terminal shows *wanted* (urwid redraws only the
        cells that change, so the screen is read, not the stream)."""
        for _ in range(seconds):
            if wanted in shown():
                return
            nav_pause(child)
        raise AssertionError(f"{wanted!r} is not on the screen:\n{shown()}")

    def gone(unwanted: str, *, seconds: int = 30) -> None:
        for _ in range(seconds):
            if unwanted not in shown():
                return
            nav_pause(child)
        raise AssertionError(f"{unwanted!r} stays on the screen:\n{shown()}")

    def list_lines() -> list[str]:
        return [line for line in screen.display if line[1:6] == "2025-"]

    try:
        # The first start: the list is read by the other process and comes
        # in while the screen is up (the categories last).
        see("Ekoplaza", seconds=90)
        see("groceries:ekoplaza", seconds=90)
        see("q quit")
        receipt, row = list_lines()
        # The event's bar over its one line, the receipt, the eye.
        assert receipt.startswith(" 2025-01-15  │ market"), receipt
        assert "🏦" in receipt and "👁" in receipt and "🧾" in receipt, receipt
        assert "| groceries:ekoplaza " in receipt, receipt
        assert "🏦" in row and "👁" in row and "🧾" not in row, row
        # Nothing but the column names, the list and the line of keys.
        assert screen.display[0].split()[:2] == ["date", "event"]
        assert [n for n, line in enumerate(screen.display) if line.strip()] == [
            0,
            1,
            2,
            39,
        ], shown()

        # 1. The event of the receipt's days is first: e, Enter.
        child.send("e")
        see("New event")
        child.send("\r")
        see("2025-01-15 ─┤ market")
        child.send("e")  # and out again, and in again
        see("2025-01-15  │ market")
        child.send("e\r")
        see("2025-01-15 ─┤ market")

        # 2. The bank row: a known tag, unfollowable, a new tag, a new event.
        child.send(DOWN)
        child.send("t")
        see("New tag")
        see("garden-shed  (0)")
        child.send("\r")
        see("| garden-shed ")
        child.send("f")
        gone("👁     Voorbeeld")
        child.send("t")
        see("garden-shed  (1)")
        child.send(UP)
        child.send("\r")
        see("Name")
        child.send("kitchen\r")
        see("| garden-shed, kitchen ")
        child.send("e")
        see("New event")  # first: the row lies in no event's days
        child.send("\r")
        see("From (YYYY-MM-DD)")
        child.send("flea-market\t")
        child.send(BACKSPACE * 10 + "2025-02-19\t")
        child.send(BACKSPACE * 10 + "2025-02-21\r")
        see("2025-02-20 ─┤ flea-market")
        gone("From (YYYY-MM-DD)")

        # 3. Search in the bar above the list; a wider column, remembered.
        child.send(CTRL_F)
        see("Search description:")
        child.send("voor*winkel")
        see("Search description: voor*winkel")
        gone("Ekoplaza")
        (only,) = list_lines()
        assert "garden-shed, kitchen" in only, only
        assert screen.display[0].startswith("Search description"), shown()
        child.send(ALT_LEFT)
        see("Search amount:")
        child.send(ALT_LEFT)
        see("Search tags:")
        gone("Voorbeeld")
        child.send(ESC)
        see("Ekoplaza")
        gone("Search tags")
        before = screen.display[0].index("amount")
        child.send(SHIFT_RIGHT)
        child.send(SHIFT_RIGHT)
        nav_pause(child)
        for _ in range(20):
            if screen.display[0].index("amount") == before + 2:
                break
            nav_pause(child)
        assert screen.display[0].index("amount") == before + 2, shown()
        child.send("q")
        child.expect("7 change\\(s\\) this run on 2 item\\(s\\)", timeout=30)
        child.expect(pexpect.EOF, timeout=30)
    except (pexpect.TIMEOUT, AssertionError):
        print(shown())  # what the terminal showed
        raise
    finally:
        child.close(force=True)

    (label_path,) = (root / "receipt_labels").glob(
        "*/receipt_image_to_obj_label.json"
    )
    assert json.loads(label_path.read_text())["tags"] == ["winter-market"]
    stored = yaml.safe_load((root / "transaction_tags.yaml").read_text())
    (row,) = stored["transactions"]
    assert row["tags"] == ["garden-shed", "kitchen", "flea-market"]
    assert row["traceable"] is False
    assert row["text"] == "Voorbeeld Winkel | pas 12"

    definitions = yaml.safe_load((root / "tags.yaml").read_text())
    assert definitions["flea-market"] == {
        "from": "2025-02-19",
        "to": "2025-02-21",
    }
    assert definitions["kitchen"] is None
    assert (root / "tags.yaml").read_text().startswith(TAGS_YAML)
    view = json.loads((root / ".tag_backlog_view.json").read_text())
    assert view["widths"]["tags"] == 22 and view["column"] == "tags"

    # The next start has the list at once: the screen as it was left is
    # painted before the program is loaded, and what was changed is there.
    import time

    started = time.monotonic()
    again = pexpect.spawn(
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
        timeout=60,
    )
    try:
        again.expect("garden-shed, kitchen", timeout=30)
        first_page = time.monotonic() - started
        # Typed at once: kept until the screen is loaded (f and f again:
        # two changes that leave the line as it was).
        again.send("ffq")
        again.expect("2 change\\(s\\) this run on 2 item\\(s\\)", timeout=30)
        again.expect(pexpect.EOF, timeout=30)
    finally:
        again.close(force=True)
    # Reading it all took many seconds the first time.
    assert first_page < 2.0, first_page

    # 4. The pipeline puts all of it into the journal.
    pipeline = subprocess.run(
        [
            "hledger_preprocessor",
            "--config",
            config_path,
            "--run-pipeline",
            "--non-interactive",
        ],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        stdin=subprocess.DEVNULL,
    )
    assert pipeline.returncode == 0, (
        pipeline.stdout[-3000:] + pipeline.stderr[-3000:]
    )
    # hledger-flow writes one per folder level: the top one has them all.
    journal = min(root.rglob("all-years.journal"), key=lambda p: len(p.parts))

    def hledger_print(query: str) -> str:
        return subprocess.run(
            ["hledger", "print", "-f", str(journal), query],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    event = hledger_print("tag:winter-market")
    assert "groceries:ekoplaza" in event and "42.17" in event, event
    assert "traceable" not in event, event  # nothing said: no traceable tag
    shed = hledger_print("tag:garden-shed")
    assert "pas 12" in shed and "9.99" in shed, shed
    assert "traceable:no" in shed, shed
    assert hledger_print("tag:flea-market") == shed
    assert hledger_print("tag:kitchen") == shed
    assert "pas 12" not in event and "ekoplaza" not in shed
