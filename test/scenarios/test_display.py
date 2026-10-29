"""Plain display values and the DAG text derived from the golden runs.

The derived DAG overlay is what the site shows for scenario nodes.  These
tests pin the wording rules: the price is what was paid (handed over minus
change), money carries its symbol, and no template doubles a word
("wallet wallet").
"""

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scenarios.harness.derive_dag import DERIVED_FILE, derive  # noqa: E402
from scenarios.harness.display import (  # noqa: E402
    account_words,
    date_words,
    display_facts,
    money,
)
from scenarios.harness.manifest import all_manifests  # noqa: E402

MANIFESTS = {m.id: m for m in all_manifests()}


def _facts(scenario_id: str) -> dict:
    record = json.loads(MANIFESTS[scenario_id].run_record_path.read_text())
    return record["facts"]


@pytest.mark.parametrize(
    "amount,currency,expected",
    [
        (5.0, "EUR", "€5"),
        (42.17, "EUR", "€42.17"),
        (117.5, "EUR", "€117.50"),
        (100.0, "GBP", "£100"),
        (0.0025, "BTC", "0.0025 BTC"),
        (-25.0, "EUR", "-€25"),
    ],
)
def test_money(amount, currency, expected) -> None:
    assert money(amount=amount, currency=currency) == expected


def test_plain_words() -> None:
    assert (
        account_words(bank="wallet", account_type="physical") == "your wallet"
    )
    assert (
        account_words(bank="triodos", account_type="checking")
        == "your Triodos checking account"
    )
    assert date_words(iso_date="2025-02-10") == "10 February 2025"


def test_cash_price_is_handed_over_minus_change() -> None:
    """US-2b.2: a 20 note for a 5 coffee with 15 change costs 5, not 20."""
    values = display_facts(facts=_facts("US-2b.2"))
    assert values["handed_over"] == "€20"
    assert values["change_back"] == "€15"
    assert values["paid"] == "€5"


def test_derived_overlay_is_current() -> None:
    """The committed overlay equals a fresh derivation from the goldens."""
    committed = yaml.safe_load(DERIVED_FILE.read_text())
    assert committed == derive(list(MANIFESTS.values())), (
        "user_stories/dag/userstory_dag_derived.yaml is stale; run "
        "`python -m scenarios.harness.derive_dag`"
    )


def test_coffee_story_says_what_was_paid() -> None:
    nodes = derive(list(MANIFESTS.values()))["nodes"]
    assert (
        nodes["jrnl_coffee_cash"]["desc"] == "You paid €5 for coffee with cash"
    )
    assert "€5" in nodes["lbl_coffee_cash"]["label"]
    assert "€20" not in nodes["jrnl_coffee_cash"]["label"]


def test_no_doubled_words_or_unfilled_templates() -> None:
    nodes = derive(list(MANIFESTS.values()))["nodes"]
    for node_id, entry in nodes.items():
        for key, text in entry.items():
            flat = " ".join(text.split())
            doubled = re.search(r"\b(\w+) \1\b", flat, flags=re.IGNORECASE)
            assert not doubled, f"{node_id}.{key} repeats {doubled.group(0)!r}"
            assert "{" not in text and "}" not in text, (node_id, key, text)


def test_bank_rows_on_a_scenario_path_come_from_its_fixture() -> None:
    """A scenario story's bank statement nodes are bound to the scenario's
    own bank CSV rows, so their date and amount cannot go stale (US-2b.3
    once showed 2025-01-15 for a withdrawal on 2025-03-20)."""
    sys.path.insert(0, str(REPO_ROOT / "user_stories" / "dag"))
    from story_components import get_story_by_id, load_dag_data

    from scenarios.harness.derive_dag import fixture_values

    data = load_dag_data()
    nodes = derive(list(MANIFESTS.values()))["nodes"]
    for scenario_id, manifest in MANIFESTS.items():
        story = get_story_by_id(data=data, story_id=scenario_id) or {}
        path = {n for p in story.get("paths") or [] for n in p}
        bound = manifest.dag.get("node_bindings", {})
        rows = fixture_values(manifest=manifest)
        for node_id in sorted(n for n in path if n.startswith("csv_")):
            assert node_id in bound, (
                f"{scenario_id}: bank row {node_id} is not bound to the "
                "scenario's bank CSV fixture (dag.node_bindings)"
            )
            label = nodes[node_id]["label"]
            assert any(rows[k] in label for k in rows if k.endswith("_date")), (
                scenario_id,
                node_id,
                label,
            )
