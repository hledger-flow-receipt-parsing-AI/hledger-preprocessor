"""c in --tag-backlog: another bookkeeping category for a line, in the rules
for a bank row and in the label for a cash receipt.

All shops, categories and amounts here are invented.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from hledger_core.categorisation.rules import (
    Condition,
    RowView,
    Rule,
    RuleStore,
    matching_rules,
)
from hledger_core.tag_backlog import (
    KIND_BANK,
    KIND_CARD,
    KIND_RECEIPT,
    BacklogItem,
)

from hledger_preprocessor.categorisation.tag_backlog_category import (
    CategoryChanger,
)
from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    SEVERAL_RULES,
    Snapshot,
    stat_of,
)


def _row(day: int, payee: str, amount: float = 4.5) -> dict:
    return {
        "row_id": f"alex:examplebank:checking#{day}{payee}",
        "direction": "debit",
        "payee": payee,
        "description": "card payment",
        "counter_account": "",
        "own_account": "alex:examplebank:checking",
        "amount": amount,
        "date": f"2025-06-{day:02d}-00-00-00",
    }


def _bank(item_id: str, day: int, payee: str, rule, category: str, **more):
    return BacklogItem(
        item_id=item_id,
        day=date(2025, 6, day),
        amount=4.5,
        currency="EUR",
        title=payee,
        kind=more.pop("kind", KIND_BANK),
        category=category,
        default_traceable=True,
        source={"rule": rule, "row": _row(day, payee), **more},
    )


@pytest.fixture
def world(tmp_path: Path):
    rules = tmp_path / "categorisation_rules.yaml"
    RuleStore(
        rules=[
            Rule(
                id=1,
                direction="debit",
                match=(
                    Condition(field="payee", op="contains", value="bakery"),
                ),
                target="food:bakery",
            ),
            Rule(
                id=2,
                direction="debit",
                match=(Condition(field="payee", op="contains", value="tool"),),
                target="tools",
            ),
        ],
        path=str(rules),
    ).save()
    categories = tmp_path / "categories.yaml"
    categories.write_text("food:\n  bakery:\n  cake:\ntools:\ngifts:\n")
    label = tmp_path / "label.json"
    label.write_text(
        json.dumps({"receipt_category": "food:bakery", "tags": ["a"]}, indent=4)
    )
    items = [
        _bank("row:1", 1, "Bakery Example", 1, "food:bakery"),
        _bank("row:2", 2, "Bakery Example", 1, "food:bakery"),
        _bank("row:2b", 2, "Bakery Example", 1, "food:bakery"),  # a twin
        _bank(
            "receipt:tool",
            3,
            "Toolshop",
            2,
            "tools",
            kind=KIND_CARD,
            label=str(label),
        ),
        _bank("row:4", 4, "Unknown Shop", None, "(no rule)"),
        BacklogItem(
            item_id="receipt:cash",
            day=date(2025, 6, 5),
            amount=3.0,
            currency="EUR",
            title="Market",
            kind=KIND_RECEIPT,
            category="food:bakery",
            source={"label": str(label), "rule": None, "row": None},
        ),
    ]
    snapshot = Snapshot(
        items=items,
        inputs={str(rules): stat_of(str(rules))},
        labels={str(label): stat_of(str(label))},
        rules_path=str(rules),
        categories_path=str(categories),
    )
    changer = CategoryChanger(
        snapshot_of=lambda: snapshot, items_of=lambda: items
    )
    by_id = {item.item_id: item for item in items}

    def targets(item_id: str) -> list:
        store = RuleStore.load(path=str(rules))
        row = RowView(**by_id[item_id].source["row"])
        return [rule.target for rule in matching_rules(store=store, row=row)]

    return type(
        "World",
        (),
        dict(
            changer=changer,
            snapshot=snapshot,
            items=by_id,
            rules=rules,
            categories=categories,
            label=label,
            targets=staticmethod(targets),
        ),
    )()


def test_the_categories_of_the_file(world):
    assert world.changer.categories() == [
        "food",
        "food:bakery",
        "food:cake",
        "gifts",
        "tools",
    ]


def test_a_new_category_goes_into_the_file(world):
    assert world.changer.add_category(path="gifts:party") == "gifts:party"
    assert "gifts:party" in world.changer.categories()
    assert "party" in world.categories.read_text()


def test_how_many_lines_a_rule_books(world):
    lines = world.changer.lines_of_rule
    assert lines(item=world.items["row:1"]) == 3
    assert lines(item=world.items["receipt:tool"]) == 1
    assert lines(item=world.items["row:4"]) == 0
    assert lines(item=world.items["receipt:cash"]) == 0


def test_the_whole_rule(world):
    world.changer.change(
        item=world.items["row:1"], category="food:cake", whole_rule=True
    )
    for item_id in ("row:1", "row:2", "row:2b"):
        assert world.items[item_id].category == "food:cake"
        assert world.targets(item_id) == ["food:cake"]
    assert world.items["receipt:tool"].category == "tools"
    # The list knows the rules file as it is now: no need to read again.
    assert world.snapshot.inputs[str(world.rules)] == stat_of(str(world.rules))


def test_this_line_only(world):
    world.changer.change(
        item=world.items["row:1"], category="gifts", whole_rule=False
    )
    assert world.items["row:1"].category == "gifts"
    assert world.items["row:1"].source["rule"] == 3
    assert world.targets("row:1") == ["gifts"]  # one rule, the new one
    assert world.items["row:2"].category == "food:bakery"
    assert world.targets("row:2") == ["food:bakery"]
    # Then the rest of the rule: the line with its own rule stays.
    world.changer.change(
        item=world.items["row:2"], category="food:cake", whole_rule=True
    )
    assert world.items["row:1"].category == "gifts"
    assert world.targets("row:1") == ["gifts"]
    assert world.targets("row:2") == ["food:cake"]


def test_an_exact_twin_goes_with_its_line(world):
    world.changer.change(
        item=world.items["row:2"], category="gifts", whole_rule=False
    )
    assert world.items["row:2b"].category == "gifts"
    assert world.targets("row:2b") == ["gifts"]
    assert world.items["row:1"].category == "food:bakery"


def test_a_line_without_a_rule_gets_one(world):
    world.changer.change(
        item=world.items["row:4"], category="gifts", whole_rule=False
    )
    assert world.items["row:4"].category == "gifts"
    assert world.targets("row:4") == ["gifts"]


def test_a_card_receipt_changes_the_rule_of_its_bank_row(world):
    before = world.label.read_text()
    world.changer.change(
        item=world.items["receipt:tool"], category="gifts", whole_rule=True
    )
    assert world.targets("receipt:tool") == ["gifts"]
    assert world.label.read_text() == before


def test_a_cash_receipt_changes_its_label_and_nothing_else(world):
    rules_before = world.rules.read_text()
    world.changer.change(
        item=world.items["receipt:cash"], category="food:cake", whole_rule=False
    )
    assert json.loads(world.label.read_text()) == {
        "receipt_category": "food:cake",
        "tags": ["a"],
    }
    assert world.items["receipt:cash"].category == "food:cake"
    assert world.rules.read_text() == rules_before
    assert world.snapshot.labels[str(world.label)] == stat_of(str(world.label))


def test_what_cannot_be_changed_says_why(world):
    world.items["row:1"].category = SEVERAL_RULES
    assert "Several rules" in world.changer.problem(item=world.items["row:1"])
    world.items["receipt:cash"].source["label"] = None
    assert "no label" in world.changer.problem(item=world.items["receipt:cash"])
    world.items["row:4"].source["row"] = None
    assert "cannot be read" in world.changer.problem(item=world.items["row:4"])
    with pytest.raises(ValueError, match="cannot be read"):
        world.changer.change(
            item=world.items["row:4"], category="gifts", whole_rule=False
        )
    assert world.changer.problem(item=world.items["row:2"]) == ""


def test_rules_changed_by_someone_else_are_not_overwritten(world):
    world.rules.write_text(world.rules.read_text() + "# edited by hand\n")
    with pytest.raises(ValueError, match="rules changed"):
        world.changer.change(
            item=world.items["row:1"], category="gifts", whole_rule=True
        )
    assert world.items["row:1"].category == "food:bakery"
