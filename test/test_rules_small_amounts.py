"""An expense under 1 (say 0.45) gets its category in the journal, like
any other expense, instead of falling through to expenses:unknown.

The amounts and the category are invented.
"""

import csv
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from hledger_preprocessor.rules.generate_rules_content import (
    RulesContentCreator,
)
from hledger_preprocessor.TransactionObjects.AccountTransaction import (
    AccountTransaction,
)
from hledger_preprocessor.TransactionObjects.ProcessedTransaction import (
    ProcessedTransaction,
)


@pytest.mark.skipif(not shutil.which("hledger"), reason="needs hledger")
def test_an_expense_under_one_gets_its_category(
    temp_finance_root, tmp_path: Path
) -> None:
    from hledger_preprocessor.config.load_config import load_config

    config = load_config(
        config_path=str(temp_finance_root["config_path"]),
        pre_processed_output_dir=None,
    )
    wallet = next(ac for ac in config.accounts if not ac.has_input_csv())
    rules = RulesContentCreator(
        config=config, account_config=wallet, status="*"
    ).create_rulecontent()
    rows = [
        ProcessedTransaction(
            transaction=AccountTransaction(
                account=wallet.account,
                the_date=datetime(2025, 6, 7, 11, 15),
                tendered_amount_out=amount,
                change_returned=0.0,
            ),
            ai_classifications={"TransactionClassifier": "filler"},
            logic_classifications={"ExampleRuleBasedModel": "snacks"},
        ).to_hledger_dict()
        for amount in (0.45, 12.5)
    ]
    statement = tmp_path / "wallet.csv"
    with open(statement, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0]), quoting=csv.QUOTE_ALL
        )
        writer.writeheader()
        writer.writerows(rows)
    (tmp_path / "wallet.csv.rules").write_text(rules, encoding="utf-8")

    journal = subprocess.run(
        ["hledger", "-f", str(statement), "print"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert "unknown" not in journal
    assert journal.count("expenses:snacks") == 2
    assert "EUR0.45" in journal
