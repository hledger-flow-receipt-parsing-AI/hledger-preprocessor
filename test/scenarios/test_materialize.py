"""The fixture materialiser refuses CSV rows that cannot match the receipt."""

from pathlib import Path

import pytest
import yaml

from scenarios.harness.manifest import REPO_ROOT, Manifest
from scenarios.harness.materialize import check_bank_csv_dates

TEMPLATE = (
    REPO_ROOT
    / "test"
    / "fixtures"
    / "config_templates"
    / "1_bank_1_wallet.yaml"
)
HEADER = (
    "date,account_nr,amount,type,payee,counter_account,code,description,balance"
)


def _manifest(row_date: str, receipt_date: str, **extra) -> Manifest:
    data = {
        "id": "T",
        "script": {"date": receipt_date},
        "fixtures": {
            "bank_csv": {
                "filename": "triodos_2025.csv",
                "header": HEADER,
                "rows": [
                    f"{row_date},NL79,-50.00,debit,H&M,NL456,IC,"
                    "clothing:store,950.00"
                ],
                **extra,
            }
        },
    }
    return Manifest(path=Path("in-memory.yaml"), data=data)


def _config() -> dict:
    return yaml.safe_load(TEMPLATE.read_text())


def test_ambiguous_date_is_read_day_first() -> None:
    # 01-03-2025 must be 1 March, not 3 January (what broke the US-2b.5 demo).
    check_bank_csv_dates(
        manifest=_manifest("01-03-2025", "2025-03-01"), config_dict=_config()
    )


def test_row_outside_window_is_rejected() -> None:
    with pytest.raises(ValueError, match="day\\(s\\) from the receipt date"):
        check_bank_csv_dates(
            manifest=_manifest("18-01-2025", "2025-01-15"),
            config_dict=_config(),
        )


def test_expected_mismatch_is_allowed() -> None:
    check_bank_csv_dates(
        manifest=_manifest("18-01-2025", "2025-01-15", expect_mismatch=True),
        config_dict=_config(),
    )


def test_template_without_date_format_is_rejected() -> None:
    config = _config()
    config["account_configs"][0].pop("date_format")
    with pytest.raises(ValueError, match="date_format"):
        check_bank_csv_dates(
            manifest=_manifest("01-03-2025", "2025-03-01"), config_dict=config
        )
