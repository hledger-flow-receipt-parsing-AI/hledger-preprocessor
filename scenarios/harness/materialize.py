"""Materialise a scenario's real fixtures into a finance root.

This is the single fixture builder for a scenario.  It reads the categories,
bank CSV and starting journal from the MANIFEST (previously these were
duplicated, hardcoded, in ``gifs/automation/setup_test_environment.py`` and
``test/conftest.py``) and writes a complete finance root that
``hledger_preprocessor --tui-label-receipts`` can run against.

The hledger-flow import directory structure (``*.rules`` + working dirs) is
kept in step with the ``1_bank_1_wallet`` template used by the pilot; when new
scenarios use other templates this helper should derive it from the config.
"""

from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

import yaml

from .manifest import REPO_ROOT, Manifest


def _write_categories(root: Path, categories: dict) -> Path:
    path = root / "categories.yaml"
    path.write_text(
        yaml.safe_dump(categories, sort_keys=False, default_flow_style=False)
    )
    return path


def _write_rules(root: Path, fixtures: dict) -> Path:
    """The one-hot categorisation rules: the demo rules of the merchants
    in the fixture CSVs plus the manifest's own ``fixtures.rules``."""
    from hledger_core.categorisation.rules import Rule

    from hledger_preprocessor.categorisation.rule_based.demo_rules import (
        write_demo_rules,
    )

    extra = [Rule.from_dict(r) for r in fixtures.get("rules") or []]
    return Path(
        write_demo_rules(
            root_dir=str(root), categories=fixtures["categories"], extra=extra
        )
    )


def _write_bank_csv(root: Path, bank_csv: dict) -> Path:
    path = root / bank_csv["filename"]
    lines = [bank_csv["header"], *bank_csv.get("rows", [])]
    path.write_text("\n".join(lines) + "\n")
    return path


def _write_start_journal(root: Path, journal_text: str) -> Path:
    path = root / "start_pos" / "2024_complete.journal"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        journal_text if journal_text.endswith("\n") else journal_text + "\n"
    )
    return path


def _write_import_structure(*, root: Path, config_dict: dict) -> None:
    """Create the hledger-flow import dirs + rules for EVERY configured account.

    CSV accounts get ``import/<holder>/<bank>/<type>/<bank>.rules``; wallet /
    asset accounts get ``<currency>.rules`` and the empty
    ``asset_transaction_csvs/<holder>/<bank>/<type>/Currency.<CUR>.csv`` that
    account discovery requires.  Derived from the config, so templates with
    five wallets (US-2b.3) work without a bespoke copy of this function.
    """
    dir_paths = config_dict["dir_paths"]
    working_dir = root / dir_paths["working_subdir"]
    assets_dir = working_dir / dir_paths.get(
        "asset_transaction_csvs_dir", "asset_transaction_csvs"
    )
    for acc in config_dict["account_configs"]:
        holder, bank = acc["account_holder"], acc["bank"]
        account_type, currency = acc["account_type"], acc["base_currency"]
        import_dir = working_dir / "import" / holder / bank / account_type
        for subdir in ["1-in", "2-csv", "3-journal"]:
            (import_dir / subdir).mkdir(parents=True, exist_ok=True)
        if acc.get("input_csv_filename"):
            (import_dir / f"{bank}.rules").write_text(
                textwrap.dedent(
                    f"""\
                # hledger CSV import rules for {bank}
                skip 0
                fields date, _, amount, _, payee, _, _, description, _
                date-format %d-%m-%Y
                currency {currency}
                account1 Assets:{account_type.capitalize()}:{bank.capitalize()}
            """
                )
            )
            continue
        wallet_account = (
            f"Assets:{bank.capitalize()}:{account_type.capitalize()}:{currency}"
        )
        (import_dir / f"{currency.lower()}.rules").write_text(
            textwrap.dedent(
                f"""\
            # hledger CSV import rules for {currency} {bank}
            skip 0
            fields date, amount, description
            date-format %Y-%m-%d
            currency {currency}
            account1 {wallet_account}
        """
            )
        )
        asset_csv = (
            assets_dir
            / holder
            / bank
            / account_type
            / f"Currency.{currency}.csv"
        )
        asset_csv.parent.mkdir(parents=True, exist_ok=True)
        asset_csv.write_text(
            '"currency","account_holder","bank","account_type",'
            '"date","amount","tendered_amount_out","change_returned"\n'
        )


def check_bank_csv_dates(*, manifest: Manifest, config_dict: dict) -> None:
    """Fail early when a CSV row would never match the receipt date.

    Parses each ``bank_csv.rows`` date exactly as the pipeline does (dateutil
    with ``dayfirst`` from the account's ``date_format``) and requires it to be
    within ``matching_algo.days`` of ``script.date`` — unless the manifest says
    ``bank_csv.expect_mismatch: true`` (US-2b.10 deliberately posts late).

    This is what silently broke the US-2b.5 demo: without ``date_format`` the
    row ``01-03-2025`` was read as 3 January, the TUI flagged a mismatch and
    the scripted driver typed its answers into the wrong fields.
    """
    import csv
    import io
    from datetime import date as _date

    from dateutil import parser as date_parser

    bank_csv = manifest.fixtures.get("bank_csv")
    if not bank_csv or bank_csv.get("expect_mismatch"):
        return
    csv_accounts = [
        a for a in config_dict["account_configs"] if a.get("input_csv_filename")
    ]
    if not csv_accounts:
        return
    acc = csv_accounts[0]
    if acc["input_csv_filename"] != bank_csv["filename"]:
        raise ValueError(
            f"manifest bank_csv.filename {bank_csv['filename']!r} differs from "
            f"the template's input_csv_filename {acc['input_csv_filename']!r}"
        )
    date_format = acc.get("date_format")
    if date_format not in ("dmy", "mdy"):
        raise ValueError(
            "the config template must declare date_format: dmy|mdy for CSV"
            " accounts so ambiguous dates like 01-03-2025 parse"
            " deterministically"
        )
    mapping = acc.get("csv_column_mapping") or []
    date_col = next(
        (i for i, pair in enumerate(mapping) if pair and pair[0] == "the_date"),
        None,
    )
    if date_col is None:
        return
    receipt_date = _date.fromisoformat(str(manifest.script["date"]))
    window = int(config_dict.get("matching_algo", {}).get("days", 2))
    for row in csv.reader(io.StringIO("\n".join(bank_csv.get("rows", [])))):
        if not row:
            continue
        row_date = date_parser.parse(
            row[date_col], dayfirst=(date_format == "dmy")
        ).date()
        gap = abs((row_date - receipt_date).days)
        if gap > window:
            raise ValueError(
                f"bank CSV row dated {row_date} is {gap} day(s) from the"
                f" receipt date {receipt_date} (matching window ±{window}); set"
                " fixtures.bank_csv.expect_mismatch: true if that is intended"
            )


def materialize(manifest: Manifest, base_dir: str) -> dict[str, str]:
    """Build a complete finance root for *manifest* under *base_dir*.

    Idempotent: wipes and rebuilds so the receipt is always unlabelled and the
    state is byte-for-byte reproducible across runs.

    Returns a dict of key paths (config, root, categories, csv, journal).
    """
    # Imports that pull in the heavy hledger stack are deferred so that merely
    # importing this module (e.g. for its docstring) stays cheap.
    root = Path(base_dir)
    if root.exists():
        shutil.rmtree(root)

    for rel in [
        "receipt_images_input",
        "receipt_images_processed",
        "receipt_images",
        "asset_transaction_csvs",
        "receipt_labels",
        "hledger_plots",
        "start_pos",
    ]:
        (root / rel).mkdir(parents=True, exist_ok=True)

    fixtures = manifest.fixtures

    # 1. Config from template, root path patched.
    template_path = (
        REPO_ROOT
        / "test"
        / "fixtures"
        / "config_templates"
        / fixtures["config_template"]
    )
    config_dict = yaml.safe_load(template_path.read_text())
    config_dict["dir_paths"]["root_finance_path"] = str(root)
    config_path = root / "config.yaml"
    config_path.write_text(yaml.safe_dump(config_dict))

    # 2. Categories, CSV, starting journal — all from the manifest.
    categories_path = _write_categories(root, fixtures["categories"])
    _write_rules(root, fixtures)
    csv_path = _write_bank_csv(root, fixtures["bank_csv"])
    journal_path = _write_start_journal(root, fixtures["starting_journal"])

    # 3. hledger-flow import structure for every configured account, and
    #    the CSV-date sanity check that catches unmatchable fixtures early.
    _write_import_structure(root=root, config_dict=config_dict)
    check_bank_csv_dates(manifest=manifest, config_dict=config_dict)

    # 4. Seed the receipt image — NO label; the run recreates it.  The image
    #    is rendered from the manifest by the same renderer that produces the
    #    site's receipt pane and highlight boxes, named after
    #    ``receipt_image_stem`` so DAG, page and label all name one file.
    from gifs.automation.receipt_renderer import render, view_from_manifest

    stem = fixtures.get("receipt_image_stem")
    if not stem:
        raise ValueError(
            f"{manifest.id}: fixtures.receipt_image_stem is required"
        )
    image, _boxes = render(view=view_from_manifest(manifest=manifest))
    dir_paths = config_dict["dir_paths"]
    image.convert("RGB").save(
        root / dir_paths["receipt_images_input_dir"] / f"{stem}.jpg", "JPEG"
    )
    image.convert("RGB").save(
        root
        / dir_paths["receipt_images_processed_dir"]
        / f"{stem}_cropped.jpg",
        "JPEG",
    )

    return {
        "config": str(config_path),
        "root": str(root),
        "categories": str(categories_path),
        "csv": str(csv_path),
        "journal": str(journal_path),
    }


def main(argv: list[str] | None = None) -> int:
    """``python -m scenarios.harness.materialize <id> --base-dir DIR`` prints
    the materialised config path (used by gifs/scripts/record_scenario.sh)."""
    import argparse
    import tempfile

    from .manifest import load_manifest

    parser = argparse.ArgumentParser(
        description="Materialise a scenario's fixtures"
    )
    parser.add_argument("scenario")
    parser.add_argument("--base-dir", default=None)
    args = parser.parse_args(argv)
    manifest = load_manifest(args.scenario)
    base_dir = args.base_dir or str(
        Path(tempfile.gettempdir()) / f"hledger_scenario_{manifest.slug}"
    )
    paths = materialize(manifest, base_dir)
    print(paths["config"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
