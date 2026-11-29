"""--tag-backlog: the items made from receipts and bank rows, where their
tags are written, and how bank-row tags reach the journal.

All shops, accounts, tags and amounts here are invented.
"""

import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import List

import pytest
from hledger_core.tag_backlog import KIND_BANK, KIND_CARD, KIND_RECEIPT
from hledger_core.transaction_tags import RowTags, TransactionTagStore

from hledger_preprocessor.categorisation.journal_tags import (
    load_row_tags,
    receipt_journal_comment,
)
from hledger_preprocessor.categorisation.tag_backlog_runner import (
    NO_BANK_ROW_NOTE,
    NO_RULE,
    SEVERAL_RULES,
    build_items,
    photos_of,
    receipt_key,
    rule_categoriser,
)
from hledger_preprocessor.categorisation.tag_backlog_screen import (
    ReceiptWindow,
    make_saver,
)
from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    Snapshot,
    stat_of,
    write_label_tags,
)
from hledger_preprocessor.Currency import Currency
from hledger_preprocessor.TransactionObjects.Account import Account
from hledger_preprocessor.TransactionObjects.AccountTransaction import (
    AccountTransaction,
)

BANK = Account(
    base_currency=Currency.EUR,
    account_holder="sam",
    bank="examplebank",
    account_type="checking",
)
WALLET = Account(
    base_currency=Currency.EUR,
    account_holder="sam",
    bank="wallet",
    account_type="physical",
)


def _config(root: Path):
    paths = {
        "root_finance_path": str(root),
        "receipt_labels_dir": str(root / "receipt_labels"),
    }
    bank_config = SimpleNamespace(account=BANK, has_input_csv=lambda: True)
    wallet_config = SimpleNamespace(account=WALLET, has_input_csv=lambda: False)
    return SimpleNamespace(
        dir_paths=SimpleNamespace(
            get_path=lambda name, absolute=True: paths[name]
        ),
        file_names=SimpleNamespace(
            tui_label_filename="receipt_image_to_obj_label"
        ),
        csv_encoding="utf-8",
        accounts=[bank_config, wallet_config],
    )


def _paid(account: Account, amount: float, day: int):
    return AccountTransaction(
        account=account,
        the_date=datetime(2025, 6, day, 11, 15),
        tendered_amount_out=amount,
        change_returned=0.0,
    )


def _receipt(root: Path, shop: str, *payments, tags: List[str] = ()):
    total = sum(p.tendered_amount_out for p in payments)
    return SimpleNamespace(
        the_date=payments[0].the_date,
        tags=list(tags),
        shop_identifier=SimpleNamespace(name=shop),
        raw_img_filepath=str(root / "photos" / f"{shop}.jpg"),
        get_both_item_types=lambda: list(payments),
        get_net_exchange_amount=lambda: {Currency.EUR: total},
    )


class Row(SimpleNamespace):
    def get_hash(self) -> int:
        return hash((self.the_date, self.tendered_amount_out, self.text))


def _row(amount: float, day: int, text: str):
    return Row(
        account=BANK,
        the_date=datetime(2025, 6, day),
        tendered_amount_out=amount,
        change_returned=0.0,
        other_party_name=text,
        description="card payment",
        text=text,
    )


@pytest.fixture
def world(tmp_path: Path):
    cash = _receipt(tmp_path, "Bakery", _paid(WALLET, 4.5, 2))
    card = _receipt(tmp_path, "Toolshop", _paid(BANK, 30.0, 3))
    lost = _receipt(tmp_path, "Lostshop", _paid(BANK, 12.0, 4))
    again = _receipt(tmp_path, "Bakery", _paid(WALLET, 4.5, 2))  # 2nd photo
    rows = [
        _row(30.0, 3, "Toolshop"),
        _row(12.0, 4, "Lostshop"),
        _row(12.0, 4, "Lostshop"),  # two rows alike: no unique link
        _row(-900.0, 5, "Employer"),
    ]
    store = TransactionTagStore(path=str(tmp_path / "transaction_tags.yaml"))
    return SimpleNamespace(
        config=_config(tmp_path),
        receipts=[cash, card, lost, again],
        rows=rows,
        store=store,
        root=tmp_path,
    )


def _build(world):
    return {
        item.title: item
        for item in build_items(
            config=world.config,
            receipts=world.receipts,
            transactions=world.rows,
            store=world.store,
        )
    }


def test_one_item_per_purchase(world):
    items = _build(world)
    assert sorted(items) == [
        "Bakery",
        "Employer | card payment",
        "Lostshop",
        "Lostshop | card payment",
        "Toolshop",
    ]
    assert items["Bakery"].kind == KIND_RECEIPT
    assert items["Toolshop"].kind == KIND_CARD
    assert (
        items["Toolshop"]
        .other_ids[0]
        .startswith("row:sam:examplebank:checking|")
    )
    assert items["Employer | card payment"].kind == KIND_BANK
    assert items["Employer | card payment"].amount == -900.0


def test_receipts_are_known_by_their_photo(world):
    items = _build(world)
    assert items["Bakery"].item_id == "receipt:photos/Bakery.jpg"
    assert (
        receipt_key(
            config=world.config,
            receipt=SimpleNamespace(raw_img_filepath="/elsewhere/x.jpg"),
        )
        == "/elsewhere/x.jpg"
    )


def test_default_traceability_and_why(world):
    items = _build(world)
    assert (
        items["Bakery"].default_traceable,
        items["Bakery"].default_reason,
    ) == (
        False,
        "cash",
    )
    assert items["Toolshop"].default_traceable is True
    lost = items["Lostshop"]
    assert lost.default_traceable is True
    assert lost.note == NO_BANK_ROW_NOTE
    assert items["Employer | card payment"].default_reason == "bank CSV"


def test_what_was_said_about_a_linked_row_shows_on_its_receipt(world):
    row_id = _build(world)["Toolshop"].other_ids[0][len("row:") :]
    world.store.set_row(
        row=RowTags(row_id=row_id, tags=["workbench"], traceable=False)
    )
    toolshop = _build(world)["Toolshop"]
    assert toolshop.tags == ["workbench"]
    assert toolshop.traceable is False


def _write_label(world, shop: str, extra=None) -> Path:
    folder = world.root / "receipt_labels" / f"hash-{shop}"
    folder.mkdir(parents=True)
    path = folder / "receipt_image_to_obj_label.json"
    data = {
        "raw_img_filepaths": [str(world.root / "photos" / f"{shop}.jpg")],
        "the_date": "2025-06-03T11:15:00",
        "shop_identifier": {"name": shop, "address": {"city": "Ütrecht"}},
    }
    data.update(extra or {})
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")
    return path


def test_receipt_tags_go_into_the_label_and_nothing_else(world):
    path = _write_label(world, "Toolshop")
    before = json.loads(path.read_text(encoding="utf-8"))
    items = _build(world)
    row_id = items["Toolshop"].other_ids[0][len("row:") :]
    world.store.set_row(row=RowTags(row_id=row_id, tags=["old"]))
    snapshot = Snapshot(items=list(items.values()))
    save = make_saver(store=world.store, snapshot_of=lambda: snapshot)

    save(items["Toolshop"], ["workbench"], False)

    after = json.loads(path.read_text(encoding="utf-8"))
    assert after.pop("tags") == ["workbench", "untraceable"]
    assert after == before
    assert path.read_text(encoding="utf-8") == json.dumps(
        dict(before, tags=["workbench", "untraceable"]), indent=4
    )
    # The receipt now holds what was said about its bank row.
    assert world.store.row(row_id=row_id) is None
    # The list knows the label as it is now: not changed by someone else.
    assert items["Toolshop"].source["label_tags"] == [
        "workbench",
        "untraceable",
    ]
    assert snapshot.labels[str(path)] == stat_of(str(path))


def test_bank_row_tags_go_into_the_store(world):
    items = _build(world)
    save = make_saver(store=world.store, snapshot_of=lambda: None)
    employer = items["Employer | card payment"]
    save(employer, ["salary-2025"], True)
    said = world.store.row(row_id=employer.item_id[len("row:") :])
    assert said.tags == ["salary-2025"]
    assert said.traceable is True
    assert said.day == date(2025, 6, 5)
    assert said.text == "Employer | card payment"


def test_a_receipt_without_label_file_is_not_saved(world):
    items = _build(world)
    assert items["Bakery"].source["label"] is None
    save = make_saver(store=world.store, snapshot_of=lambda: Snapshot(items=[]))
    with pytest.raises(FileNotFoundError, match="no label found"):
        save(items["Bakery"], ["x"], None)


def test_write_label_tags_refuses_what_is_no_label(tmp_path):
    path = tmp_path / "x.json"
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match="not a receipt label"):
        write_label_tags(label_filepath=str(path), tags=["a"], encoding="utf-8")


class TestJournal:
    def test_a_bank_row_carries_its_own_tags(self):
        comment = receipt_journal_comment(
            receipt=None,
            csv_accounts=set(),
            row_tags=RowTags(row_id="r", tags=["salary-2025"], traceable=False),
        )
        assert comment == "salary-2025:, traceable:no"

    def test_row_tags_add_to_the_receipts_and_its_traceability_wins(self):
        receipt = SimpleNamespace(
            tags=["workbench", "traceable"], get_both_item_types=lambda: []
        )
        comment = receipt_journal_comment(
            receipt=receipt,
            csv_accounts=set(),
            row_tags=RowTags(
                row_id="r", tags=["garden", "workbench"], traceable=False
            ),
        )
        assert comment == "workbench:, garden:, traceable:no"

    def test_without_row_tags_nothing_changes(self):
        receipt = SimpleNamespace(
            tags=["workbench"], get_both_item_types=lambda: []
        )
        assert (
            receipt_journal_comment(receipt=receipt, csv_accounts=set())
            == "workbench:"
        )

    def test_load_row_tags(self, world):
        assert load_row_tags(config=world.config) is None
        world.store.set_row(row=RowTags(row_id="r", tags=["x"]))
        world.store.save()
        loaded = load_row_tags(config=world.config)
        assert loaded.row(row_id="r").tags == ["x"]


def test_categories_come_from_the_rules_and_the_cash_receipt(world):
    world.receipts[0].receipt_category = "groceries:bakery"
    items = {
        item.title: item
        for item in build_items(
            config=world.config,
            receipts=world.receipts,
            transactions=world.rows,
            store=world.store,
            category_of=lambda row: (f"rule:{row.text.lower()}", 7),
        )
    }
    assert items["Bakery"].category == "groceries:bakery"
    assert items["Toolshop"].category == "rule:toolshop"  # its bank row's
    assert items["Employer | card payment"].category == "rule:employer"
    assert items["Lostshop"].category == ""  # no category on the receipt
    # What changing a category needs: the rule, and the row as rules see it.
    assert items["Bakery"].source["rule"] is None
    assert items["Bakery"].source["row"] is None
    assert items["Toolshop"].source["rule"] == 7
    assert items["Employer | card payment"].source["rule"] == 7


def test_rule_categoriser(tmp_path):
    from hledger_core.categorisation.rules import Condition, Rule, RuleStore

    path = tmp_path / "rules.yaml"
    store = RuleStore(
        rules=[
            Rule(
                id=1,
                direction="debit",
                match=(Condition(field="payee", op="contains", value="Tool"),),
                target="tools:hand",
            ),
            Rule(
                id=2,
                direction="debit",
                match=(Condition(field="payee", op="contains", value="shop"),),
                target="shops",
            ),
        ],
        path=str(path),
    )
    store.save()
    config = SimpleNamespace(categorisation_rules_path=lambda: str(path))
    category_of = rule_categoriser(config=config)

    from hledger_core.TransactionObjects.Posting import TransactionCode

    def bank_row(payee: str) -> Row:
        row = _row(5.0, 1, payee)
        row.transaction_code = TransactionCode.DEBIT
        row.other_party_account_name = None
        row.extra = {}
        return row

    assert category_of(bank_row("Tool")) == ("tools:hand", 1)
    assert category_of(bank_row("Bakery")) == (NO_RULE, None)
    assert category_of(bank_row("Toolshop")) == (SEVERAL_RULES, None)
    from hledger_preprocessor.categorisation.tag_backlog_runner import (
        row_view,
    )

    assert row_view(row=bank_row("Tool")) == {
        "row_id": row_view(row=bank_row("Tool"))["row_id"],
        "direction": "debit",
        "payee": "Tool",
        "description": "card payment",
        "counter_account": "",
        "own_account": "sam:examplebank:checking",
        "amount": 5.0,
        "date": "2025-06-01-00-00-00",
    }
    assert row_view(row=object()) is None
    # No rules file yet: no row has a rule.
    missing = SimpleNamespace(
        categorisation_rules_path=lambda: str(tmp_path / "none.yaml")
    )
    assert rule_categoriser(config=missing)(bank_row("Tool")) == (
        NO_RULE,
        None,
    )
    # A broken one: no category column rather than no backlog.
    broken = tmp_path / "broken.yaml"
    broken.write_text("rules: [{id: x}]\n")
    config = SimpleNamespace(categorisation_rules_path=lambda: str(broken))
    assert rule_categoriser(config=config)(bank_row("Tool")) == ("", None)


class TestReceiptWindow:
    def test_the_cropped_photo_first_then_the_photo_as_taken(
        self, world, monkeypatch
    ):
        pass

        photos = world.root / "photos"
        photos.mkdir()
        raw = photos / "Toolshop.jpg"
        raw.write_bytes(b"raw")
        cropped = world.root / "cropped.jpg"
        from hledger_config.config import load_config

        monkeypatch.setattr(
            load_config,
            "raw_receipt_img_filepath_to_cropped",
            lambda **kwargs: str(cropped),
        )
        receipt = world.receipts[1]
        receipt.raw_img_filepaths = [str(raw)]
        assert photos_of(config=world.config, receipt=receipt) == [
            str(cropped),
            str(raw),
        ]
        window = ReceiptWindow()
        item = _build(world)["Toolshop"]
        assert item.source["photos"] == [str(cropped), str(raw)]
        assert window.photo_of(item=item) == str(raw)
        cropped.write_bytes(b"cropped")
        assert window.photo_of(item=item) == str(cropped)

    def test_show_puts_the_photo_in_the_preview_window(
        self, world, monkeypatch
    ):
        from types import SimpleNamespace

        monkeypatch.delenv("HLEDGER_PREPROCESSOR_HEADLESS", raising=False)
        shown = []
        handlers = {}
        canvas = SimpleNamespace(
            draw=lambda: shown.append("draw"),
            flush_events=lambda: shown.append("flush"),
            mpl_connect=handlers.__setitem__,
        )

        def fake_preview(*, image_path, title):
            shown.append((image_path, title))
            return SimpleNamespace(canvas=canvas, number=1), None

        monkeypatch.setattr(
            "hledger_receipt_processing.receipts_to_objects.receipt_preview"
            ".show_receipt_preview",
            fake_preview,
        )
        window = ReceiptWindow()
        monkeypatch.setattr(window, "photo_of", lambda item: "/x/p.jpg")
        item = _build(world)["Toolshop"]
        ok, message = window.show(item)
        assert ok, message
        assert shown == [("/x/p.jpg", "2025-06-03  Toolshop"), "draw", "flush"]
        assert "Showing the receipt of 2025-06-03 (p.jpg)" in message

        # Esc typed in the window itself closes it; other keys do not.
        closed = []
        monkeypatch.setattr(
            "hledger_receipt_processing.receipts_to_objects.receipt_preview"
            ".close_receipt_preview",
            lambda: closed.append(True),
        )
        handlers["key_press_event"](SimpleNamespace(key="a"))
        assert closed == []
        handlers["key_press_event"](SimpleNamespace(key="escape"))
        assert closed == [True]
        assert window.pump() is False

    def test_headless_and_missing_photos_say_so(self, world, monkeypatch):
        pass

        window = ReceiptWindow()
        item = _build(world)["Toolshop"]
        monkeypatch.setattr(window, "photo_of", lambda item: None)
        assert window.show(item) == (
            False,
            "The photo of this receipt is not found.",
        )
        monkeypatch.setattr(window, "photo_of", lambda item: "/x/p.jpg")
        monkeypatch.setenv("HLEDGER_PREPROCESSOR_HEADLESS", "1")
        assert window.show(item) == (
            False,
            "No receipt window in a headless run.",
        )
        assert window.pump() is False  # nothing open
