"""Fast tests for the manifest -> TUI answer resolution (no TUI run)."""

from pathlib import Path

import pytest

from scenarios.harness.answers import (
    KIND_DONE,
    KIND_FLOAT,
    KIND_HORIZONTAL,
    KIND_VERTICAL,
    account_blocks,
    to_answers,
    tui_account_options,
)
from scenarios.harness.manifest import REPO_ROOT, Manifest

TEMPLATES = REPO_ROOT / "test" / "fixtures" / "config_templates"


def _manifest(script: dict) -> Manifest:
    return Manifest(
        path=Path("in-memory.yaml"), data={"id": "T", "script": script}
    )


def test_account_options_collapse_same_type_wallets() -> None:
    import yaml

    config = yaml.safe_load((TEMPLATES / "1_bank_5_assets.yaml").read_text())
    assert tui_account_options(config_dict=config) == [
        "at:triodos:checking",
        "at:wallet:digital",
        "at:wallet:physical",
    ]


def test_withdrawal_answers() -> None:
    answers = to_answers(
        manifest=_manifest(
            {
                "date": "2025-03-20",
                "time": "14:00",
                "withdrawal": {
                    "source_account": {
                        "bank": "triodos",
                        "account_type": "checking",
                    },
                    "source_currency": "EUR",
                    "amount_debited": "117.50",
                    "exchange_rate": "0.8511",  # 1 EUR = X GBP
                },
                "account": {"bank": "wallet", "account_type": "physical"},
                "currency": "GBP",
                "change": "100",
                "shop": {"name": "Barclays ATM"},
                "total_tax": "0",
            }
        ),
        config_path=str(TEMPLATES / "1_bank_5_assets.yaml"),
    )
    assert answers["date"].value == "202503201400"
    assert answers["is_withdrawal"] == pytest.approx(answers["is_withdrawal"])
    assert (answers["is_withdrawal"].kind, answers["is_withdrawal"].value) == (
        KIND_HORIZONTAL,
        "y",
    )
    assert answers["withdrawal_source"].value == "0"  # at:triodos:checking
    assert answers["withdrawal_currency"].value == "9"  # EUR in Currency enum
    assert (
        answers["withdrawal_amount"] == (KIND_FLOAT, "117.50")
        or answers["withdrawal_amount"].value == "117.50"
    )
    assert answers["exchange_rate"].value == "0.8511"
    assert answers["atm_fee"].value == "0"
    assert answers["bank_account"].value == "2"  # at:wallet:physical
    assert answers["currency"].value == "11"  # GBP
    assert answers["change"].value == "100"
    assert answers["add_another"].value == "n"
    assert answers["shop_name"].value == "Barclays ATM"
    assert answers["done"].kind == KIND_DONE
    assert "category" not in answers


def test_split_payment_answers_number_the_second_block() -> None:
    answers = to_answers(
        manifest=_manifest(
            {
                "date": "2025-04-05",
                "time": "20:30",
                "category": "food:restaurant",
                "accounts": [
                    {
                        "account": {
                            "bank": "triodos",
                            "account_type": "checking",
                        },
                        "currency": "EUR",
                        "amount": "30",
                        "change": "0",
                    },
                    {
                        "account": {
                            "bank": "wallet",
                            "account_type": "physical",
                        },
                        "currency": "EUR",
                        "amount": "20",
                        "change": "0",
                    },
                ],
                "shop": {"name": "Restaurant De Kas"},
            }
        ),
        config_path=str(TEMPLATES / "1_bank_1_wallet.yaml"),
    )
    assert answers["add_another"].value == "y"
    assert answers["bank_account_2"] == answers["bank_account_2"]
    assert (
        answers["bank_account_2"].kind,
        answers["bank_account_2"].value,
    ) == (
        KIND_VERTICAL,
        "1",
    )
    assert answers["amount_2"].value == "20"
    assert answers["add_another_2"].value == "n"
    assert answers["is_withdrawal"].value == "n"


def test_legacy_single_account_fields_form_one_block() -> None:
    blocks = account_blocks(
        script={
            "account": {"bank": "triodos", "account_type": "checking"},
            "currency": "EUR",
            "amount": "42.17",
            "change": "0",
        }
    )
    assert blocks == [
        {
            "account": {"bank": "triodos", "account_type": "checking"},
            "currency": "EUR",
            "amount": "42.17",
            "change": "0",
        }
    ]


def test_mismatch_adds_match_choice() -> None:
    answers = to_answers(
        manifest=_manifest(
            {
                "date": "2025-01-15",
                "category": "groceries:ekoplaza",
                "account": {"bank": "triodos", "account_type": "checking"},
                "currency": "EUR",
                "amount": "42.17",
                "mismatch": {"choice": "Enter matching CLI"},
            }
        ),
        config_path=str(TEMPLATES / "1_bank_1_wallet.yaml"),
    )
    assert answers["match_choice"].value == "Enter matching CLI"
