"""Facts of the pipeline session, read from the journal it wrote."""

from __future__ import annotations

import re
import subprocess  # nosec B404
from typing import Any


def _hledger(*, journal: str, args: list[str]) -> str:
    return subprocess.run(  # nosec B603 B607
        ["hledger", "-f", journal, *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _amount(*, journal: str, account: str) -> str:
    out = _hledger(
        journal=journal, args=["balance", "--flat", "--no-total", account]
    )
    match = re.search(r"(-?\d+\.\d\d)", out)
    return match.group(1) if match else ""


def collect(ctx: Any) -> dict[str, Any]:
    journal = str(ctx.root / "test_working_dir" / "all-years.journal")
    entries = _hledger(journal=journal, args=["print"])
    return {
        "bank_balance": _amount(
            journal=journal, account="assets:at:triodos:checking"
        ),
        "spent_ekoplaza": _amount(
            journal=journal, account="expenses:groceries:ekoplaza"
        ),
        "spent_supermarket": _amount(
            journal=journal, account="expenses:groceries:supermarket"
        ),
        "spent_bike": _amount(journal=journal, account="expenses:repairs:bike"),
        "entries": len(re.findall(r"^\d{4}-\d\d-\d\d", entries, flags=re.M)),
    }
