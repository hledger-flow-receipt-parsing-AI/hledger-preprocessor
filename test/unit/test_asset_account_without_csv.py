"""A wallet that no receipt paid from has no CSV: preprocessing the asset
accounts skips it instead of failing on the missing file."""

from pathlib import Path

from hledger_config.config.AccountConfig import AccountConfig

from hledger_preprocessor.config.load_config import load_config
from hledger_preprocessor.generics.enums import ClassifierType, LogicType
from hledger_preprocessor.management import helper


def test_an_asset_account_without_a_csv_is_skipped(
    temp_finance_root, tmp_path: Path, monkeypatch
) -> None:
    config = load_config(
        config_path=str(temp_finance_root["config_path"]),
        pre_processed_output_dir=None,
    )
    assert config.get_account_configs_without_csv()  # the wallet
    absent = tmp_path / "no_receipts_yet" / "EUR.csv"
    monkeypatch.setattr(
        AccountConfig,
        "get_abs_csv_filepath",
        lambda self, dir_paths_config: str(absent),
    )
    calls = []
    monkeypatch.setattr(
        helper,
        "load_csv_transactions_from_file_per_year",
        lambda **kwargs: calls.append(kwargs) or {},
    )
    monkeypatch.setattr(
        helper, "pre_process_csvs", lambda **kwargs: calls.append(kwargs)
    )
    helper.preprocess_asset_csvs(
        config=config,
        labelled_receipts=[],
        models={
            ClassifierType.TRANSACTION_CATEGORY: {LogicType.RULE_BASED: []}
        },
    )
    assert calls == []
