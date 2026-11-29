import logging
import os
import shutil
from typing import Any, Dict, List, Tuple

from hledger_receipt_processing.receipts_to_objects.edit_images.receipt_window import (  # noqa: E501
    receipt_window_session,
)
from typeguard import typechecked

from hledger_preprocessor.categorisation.categoriser import classify_transaction
from hledger_preprocessor.categorisation.journal_tags import later_duplicates
from hledger_preprocessor.config.AccountConfig import AccountConfig
from hledger_preprocessor.config.Config import Config
from hledger_preprocessor.create_start import (
    export_csv_transactions_per_acount_into_each_year,
)
from hledger_preprocessor.csv_outputting.output_non_input_csv_transactions import (  # noqa: E501
    output_non_input_csv_transactions,
)
from hledger_preprocessor.csv_parsing.csv_to_transactions import (
    load_csv_transactions_from_file_per_year,
)
from hledger_preprocessor.dir_reading_and_writing import (
    assert_dir_full_hierarchy_exists,
)
from hledger_preprocessor.file_reading_and_writing import assert_file_exists
from hledger_preprocessor.generics.enums import ClassifierType, LogicType
from hledger_preprocessor.generics.GenericTransactionWithCsv import (
    GenericCsvTransaction,
)
from hledger_preprocessor.generics.Transaction import Transaction
from hledger_preprocessor.helper import assert_dir_exists, get_images_in_folder
from hledger_preprocessor.management.helper import (
    match_csv_to_csv,
    preprocess_asset_csvs,
    preprocess_generic_csvs,
)
from hledger_preprocessor.matching.helper import (
    prepare_transactions_per_account,
)
from hledger_preprocessor.matching.searching.matching import (
    manage_matching_receipts_to_transactions,
)
from hledger_preprocessor.receipt_transaction_matching.compare_transaction_to_receipt import (  # noqa: E501
    collect_non_csv_transactions,
)
from hledger_preprocessor.receipts_to_objects.edit_images.crop_image import (
    crop_images,
)
from hledger_preprocessor.receipts_to_objects.edit_images.rotate_all_images import (  # noqa: E501
    rotate_images,
)
from hledger_preprocessor.receipts_to_objects.make_receipt_labels import (
    manually_make_receipt_labels,
)
from hledger_preprocessor.rules.generate_rules_content import (
    generate_rules_file,
)
from hledger_preprocessor.TransactionObjects.AccountTransaction import (
    AccountTransaction,
)
from hledger_preprocessor.TransactionObjects.ProcessedTransaction import (
    ProcessedTransaction,
)
from hledger_preprocessor.TransactionObjects.Receipt import Receipt

logger = logging.getLogger(__name__)


@typechecked
def _should_skip_withdrawal_transaction(
    *, receipt: Receipt, config: Config
) -> bool:
    """Skip the wallet-side withdrawal entry when the receipt has been
    linked to a bank CSV transaction (via batch matching).

    When linked, the bank-side CSV preprocessing injects the
    withdrawal metadata and produces the 4-posting journal entry.
    When NOT linked, the wallet side must keep its entry as a
    fallback (the bank CSV row has no metadata, so it only produces
    a generic 2-posting transfer).
    """
    if receipt.withdrawal_metadata is None:
        return False

    # Check if any AccountTransaction in this receipt has been linked
    # to a CSV transaction (original_transaction is set).
    for acct_txn in collect_non_csv_transactions(receipt=receipt):
        if acct_txn.original_transaction is not None:
            # This receipt has been linked → bank side handles it.
            return True

    return False


# Action 0.
@typechecked
def manage_creating_new_setup(
    *, config: Config, labelled_receipts: List[Receipt]
) -> None:
    print("\n\nSTARTING NEW SETUP")

    for account_config in config.accounts:
        abs_csv_filepath: str = account_config.get_abs_csv_filepath(
            dir_paths_config=config.dir_paths
        )

        if os.path.isfile(abs_csv_filepath):
            transactions_per_year_per_account: Dict[int, List[Transaction]] = (
                load_csv_transactions_from_file_per_year(
                    config=config,
                    labelled_receipts=labelled_receipts,
                    abs_csv_filepath=abs_csv_filepath,
                    account_config=account_config,
                    csv_encoding=config.csv_encoding,
                )
            )

            export_csv_transactions_per_acount_into_each_year(
                config=config,
                account_config=account_config,
                transaction_years=list(
                    transactions_per_year_per_account.keys()
                ),
            )


# Action 1.
@typechecked
def manage_preprocessing_csvs(
    *,
    config: Config,
    models: Dict[ClassifierType, Dict[LogicType, Any]],
    labelled_receipts: List[Receipt],
    suppress_ids: object = None,
    category_overrides: object = None,
) -> None:
    if (
        config.dir_paths.get_path("pre_processed_output_dir", absolute=True)
        is None
    ):
        raise ValueError(
            "config.dir_paths.get_path('pre_processed_output_dir',"
            " absolute=True ) should be set with args.pre_processed_output_dir"
        )

    preprocess_asset_csvs(
        config=config, labelled_receipts=labelled_receipts, models=models
    )

    preprocess_generic_csvs(
        config=config,
        labelled_receipts=labelled_receipts,
        models=models,
        suppress_ids=suppress_ids,
        category_overrides=category_overrides,
    )


@typechecked
def manage_preprocessing_assets(
    *,
    config: Config,
    models: Dict[ClassifierType, Dict[LogicType, Any]],
    labelled_receipts: List[Receipt],
) -> None:
    # found_asset_years: List[int] = [2023, 2024, 2025]  # TODO: get from code.

    # Remove asset directory:
    asset_path: str = config.dir_paths.get_path(
        path_name="asset_transaction_csvs_dir", absolute=True
    )

    if os.path.isdir(asset_path):
        shutil.rmtree(asset_path)

    assert not os.path.exists(asset_path)

    non_input_csv_transactions: Dict[
        AccountConfig, List[ProcessedTransaction]
    ] = {}
    for account_config in config.get_account_configs_without_csv():
        non_input_csv_transactions[account_config] = []

    # Two photos of one receipt labelled separately: its cash payments
    # count once (the first label), not once per label.
    repeats = later_duplicates(receipts=labelled_receipts)
    for labelled_receipt in labelled_receipts:
        first = repeats.get(id(labelled_receipt))
        if first is not None:
            print(
                "WARNING: skipping a second label of the receipt of"
                f" {labelled_receipt.the_date}"
                f" ({labelled_receipt.raw_img_filepath}); its payments are"
                f" already booked from {first.raw_img_filepath}."
            )
    # relevant_transactions:Dict[Receipt,List[Transaction]]={}
    for labelled_receipt in labelled_receipts:
        if id(labelled_receipt) in repeats:
            continue
        # for net_bought_item in labelled_receipt.net_bought_items:
        all_account_transactions: List[AccountTransaction] = (
            collect_non_csv_transactions(receipt=labelled_receipt)
        )

        for receipt_account_transaction in all_account_transactions:

            for account_config in config.get_account_configs_without_csv():
                if (
                    receipt_account_transaction.account
                    == account_config.account
                ):
                    if _should_skip_withdrawal_transaction(
                        receipt=labelled_receipt,
                        config=config,
                    ):
                        continue

                    receipt_account_transaction.set_parent_receipt_category(
                        parent_receipt_category=labelled_receipt.receipt_category  # noqa: E501
                    )

                    classified_txn: ProcessedTransaction = classify_transaction(
                        txn=receipt_account_transaction,
                        ai_models_tnx_classification=models[
                            ClassifierType.TRANSACTION_CATEGORY
                        ].get(LogicType.AI, []),
                        rule_based_models_tnx_classification=models[
                            ClassifierType.TRANSACTION_CATEGORY
                        ][LogicType.RULE_BASED],
                        category_namespace=config.category_namespace,
                        parent_receipt=labelled_receipt,
                    )

                    non_input_csv_transactions[account_config].append(
                        classified_txn
                        # ProcessedTransaction(
                        #     transaction=receipt_account_transaction,
                        #     parent_receipt=labelled_receipt,
                        # )
                    )

            # TODO: loop over receipt labels and get the transactions from that account respectively.  # noqa: E501

    output_non_input_csv_transactions(
        labelled_receipts=labelled_receipts,
        config=config,
        non_input_csv_transactions=non_input_csv_transactions,
    )


# Action 2
@typechecked
def manage_generating_rules(*, config: Config) -> None:

    for account_config in config.accounts:
        assert_dir_full_hierarchy_exists(
            config=config,
            account=account_config.account,
            working_subdir=config.get_working_subdir_path(assert_exists=False),
        )
        generate_rules_file(
            config=config,
            account_config=account_config,
        )


@typechecked
def manage_generating_csv_account_rules(*, config: Config) -> None:
    """Write the hledger-flow .rules file for each CSV-input account.

    Asset accounts (wallets) are skipped: --preprocess-assets writes theirs,
    and their import directory does not exist yet at this point.
    """
    for account_config in config.accounts:
        if not account_config.has_input_csv():
            continue
        assert_dir_full_hierarchy_exists(
            config=config,
            account=account_config.account,
            working_subdir=config.get_working_subdir_path(assert_exists=False),
        )
        generate_rules_file(
            config=config,
            account_config=account_config,
        )


@typechecked
def manage_creating_receipt_img_labels_with_tui(
    *, config: Config, labelled_receipts: List[Receipt], verbose: bool
) -> Dict[str, Receipt]:
    # Ensure directories exist
    assert_dir_exists(
        dirpath=config.dir_paths.get_path(
            "receipt_images_input_dir", absolute=True
        )
    )
    assert_dir_exists(
        dirpath=config.dir_paths.get_path("receipt_labels_dir", absolute=True)
    )
    os.makedirs(
        config.dir_paths.get_path("receipt_images_input_dir", absolute=True),
        exist_ok=True,
    )
    os.makedirs(
        config.dir_paths.get_path(
            "receipt_images_processed_dir", absolute=True
        ),
        exist_ok=True,
    )

    filepath_receipt_object: Dict[str, Receipt] = {}

    raw_receipt_img_filepaths: List[str] = get_images_in_folder(
        folder_path=config.dir_paths.get_path(
            "receipt_images_input_dir", absolute=True
        )
    )

    # After a restore the photos are placeholders until --relink-images
    # has found them: a receipt without a label waits for its photo.
    from hledger_preprocessor.backup.photos import without_waiting_photos

    raw_receipt_img_filepaths, waiting_photos = without_waiting_photos(
        config=config, raw_paths=raw_receipt_img_filepaths
    )

    # One window for rotating and cropping, so it keeps its place and focus
    # from the first image to the last.
    with receipt_window_session():
        # Step 1: Rotate all images
        rotate_images(
            raw_receipt_img_filepaths=raw_receipt_img_filepaths, config=config
        )

        # Step 2: Crop all images
        crop_images(
            raw_receipt_img_filepaths=raw_receipt_img_filepaths, config=config
        )

    # Step 3: Apply image grouping.
    # Always check for a saved grouping file so that a previous
    # --group-receipts session is honoured even when only
    # --tui-label-receipts is passed.
    from hledger_receipt_processing.receipts_to_objects.group_images import (  # noqa: E501
        group_receipt_images,
        load_image_grouping,
        save_image_grouping,
    )

    image_groups: List[List[str]] = [
        [fp] for fp in raw_receipt_img_filepaths
    ]  # default: 1 image per group

    regroup = getattr(config, "_regroup", False)
    wants_grouping = getattr(config, "_group_receipts", False)

    if regroup:
        # --regroup: discard saved grouping and redo from scratch.
        # group_receipt_images still skips images that have labels.
        image_groups = group_receipt_images(
            config=config, image_paths=raw_receipt_img_filepaths
        )
    else:
        saved = load_image_grouping(config=config)
        if saved is not None:
            grouped_paths: set = {p for group in saved for p in group}
            new_images = [
                fp
                for fp in raw_receipt_img_filepaths
                if fp not in grouped_paths
            ]
            if new_images and wants_grouping:
                # Group only the new images interactively, then merge.
                print(
                    f"\n{len(new_images)} new image(s) to group"
                    f" ({len(saved)} existing groups kept)."
                )
                new_groups = group_receipt_images(
                    config=config, image_paths=new_images
                )
                image_groups = saved + new_groups
                save_image_grouping(config=config, groups=image_groups)
            else:
                # No --group-receipts or no new images: add new
                # images as singletons.
                image_groups = saved + [[fp] for fp in new_images]
                print(
                    f"Loaded existing grouping ({len(saved)} groups)."
                    + (
                        f" {len(new_images)} new image(s) added as ungrouped."
                        if new_images
                        else ""
                    )
                )
        elif wants_grouping:
            # --group-receipts but no saved state: run interactive
            image_groups = group_receipt_images(
                config=config,
                image_paths=raw_receipt_img_filepaths,
            )

    # The saved grouping still lists the photos that wait.
    image_groups = [
        group
        for group in image_groups
        if not any(path in waiting_photos for path in group)
    ]

    receipt_per_raw_img_filepath: Dict[str, Receipt] = (
        manually_make_receipt_labels(
            config=config,
            image_groups=image_groups,
            labelled_receipts=labelled_receipts,
            verbose=verbose,
        )
    )

    # Assert receipts exist
    for (
        raw_receipt_img_filepath,
        receipt_obj,
    ) in receipt_per_raw_img_filepath.items():
        assert_file_exists(filepath=raw_receipt_img_filepath)
        if raw_receipt_img_filepath in filepath_receipt_object:
            raise ValueError(
                "Error, overwriting a receipt at"
                f" filepath:{raw_receipt_img_filepath}, it is already"
                " processed."
            )
        filepath_receipt_object[raw_receipt_img_filepath] = receipt_obj

    return filepath_receipt_object


@typechecked
def manage_getting_manual_receipt_labels(
    *,
    config: Config,
    only_get_existing_jsons: bool,
    labelled_receipts: List[Receipt],
) -> Dict[str, Receipt]:
    if only_get_existing_jsons:
        # TODO: don't ask the user to make additional labels, just work with the ones you have.  # noqa: E501
        raise NotImplementedError(
            "Did not write load receipts from file without additional tui call."
        )
    else:
        # return manage_creating_receipt_img_labels_with_tui(
        #     args=args, csv_encoding=csv_encoding
        # )
        return manage_creating_receipt_img_labels_with_tui(
            config=config,
            verbose=False,
            labelled_receipts=labelled_receipts,
        )


@typechecked
def manage_matching_manual_receipt_objs_to_account_transactions(
    *,
    config: Config,
    models: Dict[ClassifierType, Dict[LogicType, Any]],
    labelled_receipts: List[Receipt],
) -> None:
    json_paths_receipt_objs: Dict[str, Receipt] = (
        manage_getting_manual_receipt_labels(
            config=config,
            labelled_receipts=labelled_receipts,
            only_get_existing_jsons=False,
        )
    )

    manage_matching_receipts_to_transactions(
        config=config,
        labelled_receipts=labelled_receipts,
        json_paths_receipt_objs=json_paths_receipt_objs,
        csv_transactions_per_account=prepare_transactions_per_account(
            labelled_receipts=labelled_receipts,
            config=config,
        ),
        models=models,
    )


@typechecked
def manage_batch_match_receipts(
    *,
    config: Config,
    labelled_receipts: List[Receipt],
) -> List[Receipt]:
    """Non-interactive batch matching: link receipt AccountTransactions to
    bank CSV rows.  Auto-links exact (1-match) hits, warns on 0 or
    multiple matches.  Returns the (possibly updated) receipt list.

    This must run BEFORE ``manage_preprocessing_assets`` and
    ``manage_preprocessing_csvs`` so that withdrawal metadata is
    available when bank CSVs are preprocessed.
    """
    from datetime import timedelta

    from hledger_preprocessor.matching.helper import (
        get_transactions_in_date_range,
    )
    from hledger_preprocessor.matching.linking.helper import (
        store_updated_receipt_label,
    )
    from hledger_preprocessor.matching.manual_actions.inject_transaction_into_receipt import (  # noqa: E501
        inject_csv_transaction_to_receipt,
        receipt_already_contains_csv_transaction,
    )

    csv_transactions_per_account = prepare_transactions_per_account(
        config=config,
        labelled_receipts=labelled_receipts,
    )
    if not csv_transactions_per_account:
        logger.info("No CSV transactions loaded — skipping batch matching.")
        return labelled_receipts

    linked_count = 0
    skipped_count = 0
    warn_count = 0

    for receipt in labelled_receipts:
        account_transactions: List[AccountTransaction] = (
            collect_non_csv_transactions(receipt=receipt)
        )

        for acct_txn in account_transactions:
            # Skip if already linked.
            if acct_txn.original_transaction is not None:
                skipped_count += 1
                continue

            # Only match against accounts that have a CSV.
            matching_account_config = None
            for ac_cfg in csv_transactions_per_account:
                if (
                    ac_cfg.account.account_holder
                    == acct_txn.account.account_holder
                    and ac_cfg.account.bank == acct_txn.account.bank
                    and ac_cfg.account.account_type
                    == acct_txn.account.account_type
                    and ac_cfg.has_input_csv()
                ):
                    matching_account_config = ac_cfg
                    break

            if matching_account_config is None:
                continue  # Account has no CSV — nothing to match.

            txns_by_year = csv_transactions_per_account[matching_account_config]
            candidates = get_transactions_in_date_range(
                transactions_per_year=txns_by_year,
                target_date=receipt.the_date,
                date_margin=timedelta(days=config.matching_algo.days),
            )

            # Filter by amount.
            from decimal import Decimal

            net_amount = float(
                Decimal(str(acct_txn.tendered_amount_out))
                - Decimal(str(acct_txn.change_returned))
            )
            amount_margin = config.matching_algo.amount_range
            matches: List[GenericCsvTransaction] = []
            for cand in candidates:
                if not isinstance(cand, GenericCsvTransaction):
                    continue
                cand_net = cand.tendered_amount_out - cand.change_returned
                if abs(
                    float(Decimal(str(cand_net)) - Decimal(str(net_amount)))
                ) <= amount_margin * max(abs(net_amount), 0.01):
                    matches.append(cand)

            if len(matches) == 1:
                found = matches[0]
                if receipt_already_contains_csv_transaction(
                    receipt=receipt, csv_transaction=found
                ):
                    skipped_count += 1
                    continue
                try:
                    inject_csv_transaction_to_receipt(
                        config=config,
                        original_receipt_account_transaction=acct_txn,
                        found_csv_transaction=found,
                        receipt=receipt,
                    )
                    store_updated_receipt_label(
                        latest_receipt=receipt, config=config
                    )
                    linked_count += 1
                except Exception as exc:
                    logger.warning(
                        "Failed to auto-link receipt %s: %s",
                        receipt.raw_img_filepath,
                        exc,
                    )
                    warn_count += 1
            elif len(matches) == 0:
                logger.info(
                    "No CSV match for receipt %s account %s (%.2f) — "
                    "bank CSV may not cover this date.",
                    receipt.raw_img_filepath,
                    acct_txn.account.to_string(),
                    net_amount,
                )
                warn_count += 1
            else:
                logger.warning(
                    "%d CSV matches for receipt %s account %s (%.2f) — "
                    "skipping (ambiguous).",
                    len(matches),
                    receipt.raw_img_filepath,
                    acct_txn.account.to_string(),
                    net_amount,
                )
                warn_count += 1

    print(
        f"Batch matching: {linked_count} linked, {skipped_count} already"
        f" linked, {warn_count} warnings."
    )
    return labelled_receipts


@typechecked
def manage_match_csv_to_csv(
    *,
    config: Config,
    labelled_receipts: List[Receipt],
) -> Tuple[Dict, Dict[str, str]]:
    """Reconcile linked-account CSV transactions (interactive).

    Auto-matches same-currency transfers and prompts the user for
    cross-currency ones.  Returns (suppress_ids, category_overrides).
    """
    return match_csv_to_csv(
        config=config,
        labelled_receipts=labelled_receipts,
    )
