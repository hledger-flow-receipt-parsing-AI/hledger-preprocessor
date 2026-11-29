"""--tag-backlog starts at once: the list as it was read last time, read
again by another process only when it is not up to date, and the picture of
the screen as it was left.

All shops, tags and amounts here are invented.
"""

import json
import os
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest
from hledger_core.tag_backlog import KIND_BANK, KIND_CARD, BacklogItem
from hledger_core.transaction_tags import RowTags, TransactionTagStore

from hledger_preprocessor.categorisation import (
    tag_backlog_screen,
    tag_backlog_start,
)
from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    Snapshot,
    is_stale,
    read_snapshot,
    refresh_tags,
    snapshot_path,
    stat_of,
    write_snapshot,
)

LABEL_NAME = "receipt_image_to_obj_label.json"


def _label(root: Path, shop: str, tags=()) -> Path:
    folder = root / "receipt_labels" / f"hash-{shop}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LABEL_NAME
    path.write_text(json.dumps({"shop": shop, "tags": list(tags)}, indent=4))
    return path


@pytest.fixture
def world(tmp_path: Path):
    """A finance root with one card receipt, one bank row and the list as
    it was read from them."""
    rules = tmp_path / "categorisation_rules.yaml"
    rules.write_text("version: 1\nrules: []\n")
    label = _label(tmp_path, "Toolshop", tags=["workbench", "untraceable"])
    receipt = BacklogItem(
        item_id="receipt:photos/Toolshop.jpg",
        day=date(2025, 6, 3),
        amount=30.0,
        currency="EUR",
        title="Toolshop",
        kind=KIND_CARD,
        category="tools:hand",
        tags=["workbench"],
        traceable=False,
        default_traceable=True,
        other_ids=("row:sam:examplebank:checking|aa|0",),
        source={
            "label": str(label),
            "photos": [str(tmp_path / "photos" / "Toolshop.jpg")],
            "label_tags": ["workbench", "untraceable"],
        },
    )
    row = BacklogItem(
        item_id="row:sam:examplebank:checking|bb|0",
        day=date(2025, 6, 5),
        amount=-900.0,
        currency="EUR",
        title="Employer | salary",
        kind=KIND_BANK,
        category="income:salary",
        default_traceable=True,
    )
    snapshot = Snapshot(
        items=[receipt, row],
        inputs={str(rules): stat_of(str(rules))},
        labels_dir=str(tmp_path / "receipt_labels"),
        label_name=LABEL_NAME,
        labels={str(label): stat_of(str(label))},
    )
    path = snapshot_path(root=str(tmp_path))
    write_snapshot(path=path, snapshot=snapshot)
    store = TransactionTagStore(path=str(tmp_path / "transaction_tags.yaml"))
    return type(
        "World",
        (),
        dict(
            root=tmp_path,
            rules=rules,
            label=label,
            path=path,
            store=store,
            read=lambda self: read_snapshot(path=path),
        ),
    )()


class TestTheListAsItWasRead:
    def test_it_comes_back_as_it_was_written(self, world):
        snapshot = world.read()
        receipt, row = snapshot.items
        assert receipt.item_id == "receipt:photos/Toolshop.jpg"
        assert receipt.day == date(2025, 6, 3) and receipt.amount == 30.0
        assert receipt.kind == KIND_CARD and receipt.category == "tools:hand"
        assert receipt.other_ids == ("row:sam:examplebank:checking|aa|0",)
        assert receipt.source["label"] == str(world.label)
        assert row.kind == KIND_BANK and row.source is None
        assert snapshot.complete and snapshot.encoding == "utf-8"
        assert [
            p.name for p in world.root.iterdir() if "tag_backlog" in p.name
        ] == [".tag_backlog_items.json"]

    def test_no_file_or_a_file_of_another_kind_is_no_list(self, tmp_path):
        path = snapshot_path(root=str(tmp_path))
        assert read_snapshot(path=path) is None
        Path(path).write_text("{not json")
        assert read_snapshot(path=path) is None
        Path(path).write_text(json.dumps({"version": 0, "items": []}))
        assert read_snapshot(path=path) is None

    def test_it_is_up_to_date_while_nothing_changed(self, world):
        assert is_stale(snapshot=world.read()) is False

    def test_a_changed_file_makes_it_stale(self, world):
        world.rules.write_text("version: 1\nrules: []\n# a new rule\n")
        assert is_stale(snapshot=world.read()) is True

    def test_a_new_label_makes_it_stale(self, world):
        _label(world.root, "Bakery")
        assert is_stale(snapshot=world.read()) is True

    def test_a_label_written_by_someone_else_makes_it_stale(self, world):
        _label(world.root, "Toolshop", tags=["something", "else"])
        assert is_stale(snapshot=world.read()) is True

    def test_a_list_without_its_categories_is_stale(self, world):
        snapshot = world.read()
        snapshot.complete = False
        assert is_stale(snapshot=snapshot) is True


class TestTheTagsThatHoldNow:
    def test_a_bank_rows_tags_come_from_the_store(self, world):
        world.store.set_row(
            row=RowTags(
                row_id="sam:examplebank:checking|bb|0",
                tags=["salary-2025"],
                traceable=False,
            )
        )
        snapshot = world.read()
        refresh_tags(snapshot=snapshot, store=world.store)
        row = snapshot.items[1]
        assert row.tags == ["salary-2025"] and row.traceable is False

    def test_a_receipts_tags_are_its_labels(self, world):
        snapshot = world.read()
        snapshot.items[0].tags = ["stale"]
        refresh_tags(snapshot=snapshot, store=world.store)
        receipt = snapshot.items[0]
        assert receipt.tags == ["workbench"] and receipt.traceable is False

    def test_a_label_written_after_the_list_is_read_again(self, world):
        _label(world.root, "Toolshop", tags=["shed", "paint"])
        snapshot = world.read()
        refresh_tags(snapshot=snapshot, store=world.store)
        receipt = snapshot.items[0]
        assert receipt.tags == ["shed", "paint"] and receipt.traceable is None
        assert snapshot.labels[str(world.label)] == stat_of(str(world.label))

    def test_what_was_said_about_its_bank_row_is_added(self, world):
        world.store.set_row(
            row=RowTags(row_id="sam:examplebank:checking|aa|0", tags=["old"])
        )
        snapshot = world.read()
        refresh_tags(snapshot=snapshot, store=world.store)
        assert snapshot.items[0].tags == ["workbench", "old"]


class FakeProcess:
    def __init__(self, code=None):
        self.returncode = code

    def poll(self):
        return self.returncode


class TestTheReader:
    def reader(self, world, monkeypatch, process):
        started = []

        def popen(command, **kwargs):
            started.append(command)
            return process

        monkeypatch.setattr(tag_backlog_screen.subprocess, "Popen", popen)
        reader = tag_backlog_screen.Reader(
            config_path="config.yaml",
            root=str(world.root),
            store=world.store,
            snapshot=world.read(),
        )
        return reader, started

    def test_nothing_new_until_it_is_started(self, world, monkeypatch):
        reader, started = self.reader(world, monkeypatch, FakeProcess())
        assert reader.poll() is None and not reader.running
        reader.start()
        assert started[0][1:] == [
            "-m",
            "hledger_preprocessor.categorisation.tag_backlog_runner",
            "config.yaml",
        ]
        assert reader.running and reader.poll() is None

    def test_the_list_it_wrote_is_taken_with_the_tags_of_now(
        self, world, monkeypatch
    ):
        process = FakeProcess()
        reader, _started = self.reader(world, monkeypatch, process)
        reader.start()
        world.store.set_row(
            row=RowTags(row_id="sam:examplebank:checking|bb|0", tags=["pay"])
        )
        fresh = world.read()
        fresh.items[1].category = "income:other"
        fresh.complete = False
        write_snapshot(path=world.path, snapshot=fresh)

        items, done, message = reader.poll()
        assert [i.category for i in items] == ["tools:hand", "income:other"]
        assert items[1].tags == ["pay"]
        assert (done, message) == (False, "")  # the categories still come
        assert reader.poll() is None

        fresh.complete = True
        write_snapshot(path=world.path, snapshot=fresh)
        process.returncode = 0
        items, done, message = reader.poll()
        assert done is True and len(items) == 2
        assert reader.snapshot.complete

    def test_asked_again_while_reading_it_reads_once_more(
        self, world, monkeypatch
    ):
        process = FakeProcess()
        reader, started = self.reader(world, monkeypatch, process)
        reader.start()
        reader.start()  # a receipt was edited meanwhile
        assert len(started) == 1
        process.returncode = 0
        assert reader.poll() is None  # not done: it starts again
        assert len(started) == 2 and reader._process is process

    def test_the_editor_is_the_whole_program_for_one_photo(self):
        command = tag_backlog_screen.edit_receipt_command(
            config_path="config.yaml", photo="/photos/a.jpg"
        )
        assert command[-4:] == [
            "--config",
            "config.yaml",
            "--edit-receipt",
            "/photos/a.jpg",
        ]
        assert "hledger_preprocessor" in command[0] + "".join(command[1:3])

    def test_a_reader_that_failed_says_where_to_look(self, world, monkeypatch):
        process = FakeProcess()
        reader, _started = self.reader(world, monkeypatch, process)
        reader.start()
        process.returncode = 1
        items, done, message = reader.poll()
        assert items is None and done is True
        assert ".tag_backlog_refresh.log" in message
        assert reader.poll() is None


class TestTheStart:
    def test_only_the_tag_backlog_starts_this_way(self):
        only = tag_backlog_start.config_path_of
        assert only(["--config", "c.yaml", "--tag-backlog"]) == "c.yaml"
        assert only(["--tag-backlog", "-c", "c.yaml"]) == "c.yaml"
        assert only(["--tag-backlog", "--config=c.yaml"]) == "c.yaml"
        assert only(["--tag-backlog"]) is None
        assert only(["--config", "c.yaml"]) is None
        assert (
            only(["--config", "c.yaml", "--tag-backlog", "--run-pipeline"])
            is None
        )

    def test_the_root_is_found_without_a_yaml_parser(self, tmp_path):
        config = tmp_path / "config.yaml"
        config.write_text(
            "# root_finance_path: /not/this\ndir_paths:\n"
            f"  root_finance_path: '{tmp_path}/finance'  # the root\n"
            "  working_subdir: work\n"
        )
        expected = f"{tmp_path}/finance"
        assert tag_backlog_start.scanned_root(str(config)) == expected
        assert tag_backlog_start.parsed_root(str(config)) == expected
        config.write_text("dir_paths: {}\n")
        assert tag_backlog_start.scanned_root(str(config)) is None
        assert tag_backlog_start.scanned_root(str(tmp_path / "no")) is None

    def test_the_page_is_painted_as_it_was_left(
        self, tmp_path, monkeypatch, capsys
    ):
        (tmp_path / tag_backlog_start.PAGE_FILENAME).write_text(
            json.dumps(
                {
                    "rows": [
                        [["36;40", " date"]],
                        [["37;40", " 2025-06-03"], ["", " Toolshop"]],
                        [["37;40", " 2025-06-05"]],
                        [["93;40", "q quit"]],
                    ]
                }
            )
        )
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        monkeypatch.setattr(os, "get_terminal_size", lambda: (80, 3))
        page = tag_backlog_start.LastPage(root=str(tmp_path))
        page.paint()
        out = capsys.readouterr().out
        assert out.startswith(tag_backlog_start.ENTER_SCREEN)
        # Three lines high: the column names, one line, the keys.
        assert "\x1b[1;1H\x1b[0;36;40m date" in out
        assert "\x1b[2;1H\x1b[0;37;40m 2025-06-03 Toolshop\x1b[0m" in out
        assert "2025-06-05" not in out
        assert "\x1b[3;1H\x1b[0;93;40mq quit" in out
        assert page.painted
        page.restore()
        assert capsys.readouterr().out == tag_backlog_start.LEAVE_SCREEN
        page.taken_over()
        page.restore()
        assert capsys.readouterr().out == ""

    def test_nothing_is_painted_without_a_page_or_a_terminal(
        self, tmp_path, monkeypatch, capsys
    ):
        page = tag_backlog_start.LastPage(root=str(tmp_path))
        page.paint()  # pytest: no terminal
        monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        page.paint()  # no page file
        assert capsys.readouterr().out == "" and not page.painted

    def test_the_screens_process_skips_the_type_checks(self):
        """In a process of its own, as the console command starts it: the
        start module alone, typeguard not loaded yet."""
        code = textwrap.dedent(
            f"""
            import importlib.util, sys
            spec = importlib.util.spec_from_file_location(
                "start", {tag_backlog_start.__file__!r}
            )
            start = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(start)
            assert "typeguard" not in sys.modules
            start.skip_type_checks()
            from typeguard import typechecked
            import hledger_core.tag_backlog
            assert "typeguard._checkers" not in sys.modules
            import typeguard
            def f(x: int) -> int:
                return x
            assert typeguard.typechecked(f) is f
            assert typeguard.typechecked()(f) is f
            assert typeguard.check_type(1, int) == 1
            print("fine")
            """
        )
        done = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True
        )
        assert done.stdout.strip() == "fine", done.stderr[-2000:]

    def test_keys_typed_while_loading_are_not_thrown_away(self):
        import termios
        import tty

        calls = []
        original = tty.setcbreak
        tty.setcbreak = lambda fd, when=termios.TCSAFLUSH: calls.append(when)
        try:
            with tag_backlog_start.keeping_typed_keys():
                tty.setcbreak(0)
            tty.setcbreak(0)
        finally:
            tty.setcbreak = original
        assert calls == [termios.TCSANOW, termios.TCSAFLUSH]
