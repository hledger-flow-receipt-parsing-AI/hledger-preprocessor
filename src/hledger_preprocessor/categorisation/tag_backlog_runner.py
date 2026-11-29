"""``--tag-backlog``: reading the list (the labelled receipts and the
bank transactions, one item per purchase) from the finance root.

This is the slow part: the receipts, the bank CSVs and the rules take many
seconds to read.  It runs in a process of its own (``refresh``, started by
tag_backlog_start) that writes the list where the screen finds it
(tag_backlog_snapshot); the screen itself never imports this module.

A receipt's tags are written into its label: only the label's "tags" key
changes.  A bank row without a receipt keeps its tags in
transaction_tags.yaml (finance root), which the pipeline adds to the
journal.  A receipt paid by card and its bank row are one item: the tags go
to the receipt and the journal hands them to the row (journal_tags).
"""

from __future__ import annotations

import glob
import json
import os
import sys
from collections import defaultdict
from typing import Any, Callable, Iterable

from hledger_core.categorisation.rules import (
    RowView,
    RuleStore,
    RuleStoreError,
)
from hledger_core.categorisation.rules.fast import RuleMatcher
from hledger_core.tag_backlog import (
    KIND_BANK,
    KIND_CARD,
    KIND_RECEIPT,
    BacklogItem,
)
from hledger_core.transaction_tags import (
    TransactionTagStore,
    receipt_item_id,
    row_ids,
    row_item_id,
    transaction_tags_file_path,
)
from typeguard import typechecked

from hledger_preprocessor.categorisation.journal_tags import (
    ReceiptLinks,
    _payments,
    csv_account_names,
    later_duplicates,
    paid_by_card_and_cash,
)
from hledger_preprocessor.categorisation.rows import load_transactions_and_rows
from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    NO_RULE,
    SEVERAL_RULES,
    Snapshot,
    label_files,
    read_snapshot,
    receipt_tags,
    snapshot_path,
    stat_of,
    write_snapshot,
)

# A bank row's bookkeeping category and the rule that gives it (None:
# no rule, or several).
Categoriser = Callable[[Any], "tuple[str, int | None]"]
NO_BANK_ROW_NOTE = (
    "Paid from a bank account, but its bank row was not found (or not"
    " uniquely): these tags stay on the receipt; tag the bank row too."
)


@typechecked
def root_of(*, config: Any) -> str:
    return config.dir_paths.get_path("root_finance_path", absolute=True)


@typechecked
def receipt_key(*, config: Any, receipt: Any) -> str:
    """The receipt's first photo, relative to the finance root."""
    path = os.path.abspath(receipt.raw_img_filepath)
    relative = os.path.relpath(path, root_of(config=config))
    return path if relative.startswith("..") else relative


@typechecked
def rule_categoriser(*, config: Any) -> Categoriser:
    """The bookkeeping category of a bank row: the target of the one rule
    of categorisation_rules.yaml that matches it, and that rule's id."""
    try:
        store = RuleStore.load(path=config.categorisation_rules_path())
    except (OSError, ValueError, RuleStoreError):
        return lambda row: ("", None)
    matcher = RuleMatcher(store=store)

    def category_of(row: Any) -> tuple[str, int | None]:
        try:
            view = RowView.from_transaction(row)
        except Exception:  # a row the rules cannot read
            return "", None
        matches = matcher.matches(row=view)
        if len(matches) == 1:
            return matches[0].target, matches[0].id
        return (NO_RULE if not matches else SEVERAL_RULES), None

    return category_of


@typechecked
def row_view(*, row: Any) -> dict[str, Any] | None:
    """The bank row as the rules see it: what changing its category needs."""
    try:
        view = RowView.from_transaction(row)
    except Exception:  # a row the rules cannot read
        return None
    return {
        "row_id": view.row_id,
        "direction": view.direction,
        "payee": view.payee,
        "description": view.description,
        "counter_account": view.counter_account,
        "own_account": view.own_account,
        "amount": view.amount,
        "date": view.date,
    }


@typechecked
def row_title(*, row: Any) -> str:
    parts = [
        str(getattr(row, name, None) or "").strip()
        for name in ("other_party_name", "description")
    ]
    return " | ".join(part for part in parts if part) or "(no text)"


@typechecked
def _row_item(
    *,
    row: Any,
    row_id: str,
    store: TransactionTagStore,
    category: str,
    rule: int | None = None,
) -> BacklogItem:
    said = store.row(row_id=row_id)
    return BacklogItem(
        item_id=row_item_id(row_id=row_id),
        day=row.the_date.date(),
        amount=float(row.tendered_amount_out - row.change_returned),
        currency=row.account.base_currency.value,
        title=row_title(row=row),
        kind=KIND_BANK,
        accounts=(row.account.to_string(),),
        category=category,
        tags=list(said.tags) if said else [],
        traceable=said.traceable if said else None,
        default_traceable=True,
        default_reason="bank CSV",
        source={"rule": rule, "row": row_view(row=row)},
    )


@typechecked
def _receipt_item(
    *,
    config: Any,
    receipt: Any,
    linked: list[tuple[Any, str]],
    store: TransactionTagStore,
    csv_accounts: set,
    category_of: Categoriser,
    labels: LabelFiles,
) -> BacklogItem:
    payments = _payments(receipt=receipt)
    accounts = tuple(
        sorted(
            {
                p.account.to_string()
                for p in payments
                if getattr(p, "account", None) is not None
            }
        )
    )
    try:
        amounts = receipt.get_net_exchange_amount()
    except Exception:  # a receipt without items
        amounts = {}
    currency, amount = next(iter(amounts.items())) if amounts else (None, 0.0)
    label_tags = [str(tag) for tag in (receipt.tags or [])]
    tags, traceable = receipt_tags(
        label_tags=label_tags,
        row_ids=[row_id for _row, row_id in linked],
        store=store,
    )
    note = ""
    if linked:
        kind = KIND_CARD
        default, reason = True, "bank CSV"
    else:
        kind = KIND_RECEIPT
        if paid_by_card_and_cash(receipt=receipt, csv_accounts=csv_accounts):
            default, reason = True, "card and cash"
        elif set(accounts) & csv_accounts:
            default, reason = True, "paid from a bank account"
            note = NO_BANK_ROW_NOTE
        else:
            default, reason = False, "cash"
    shop = getattr(getattr(receipt, "shop_identifier", None), "name", None)
    # What the journal books: the bank row's rule for a card payment, the
    # receipt's own category for cash.
    category, rule = (
        category_of(linked[0][0])
        if linked
        else (str(getattr(receipt, "receipt_category", None) or ""), None)
    )
    return BacklogItem(
        item_id=receipt_item_id(
            receipt_key=receipt_key(config=config, receipt=receipt)
        ),
        day=receipt.the_date.date(),
        amount=float(amount),
        currency=currency.value if currency is not None else "",
        title=str(shop or "(no shop)"),
        kind=kind,
        accounts=accounts,
        category=category,
        tags=tags,
        traceable=traceable,
        default_traceable=default,
        default_reason=reason,
        note=note,
        other_ids=tuple(row_item_id(row_id=row_id) for _row, row_id in linked),
        # What saving and showing the receipt need, without the receipt.
        source={
            "label": labels.find(receipt=receipt),
            # The photo the receipt is known by: what its editor is given.
            "raw": os.path.abspath(receipt.raw_img_filepath),
            "photos": photos_of(config=config, receipt=receipt),
            "label_tags": label_tags,
            "rule": rule,
            "row": row_view(row=linked[0][0]) if linked else None,
        },
    )


@typechecked
def build_items(
    *,
    config: Any,
    receipts: Iterable[Any],
    transactions: Iterable[Any],
    store: TransactionTagStore,
    category_of: Categoriser | None = None,
    labels: LabelFiles | None = None,
) -> list[BacklogItem]:
    """One item per purchase: each receipt (a second label of the same
    receipt left out), with the bank row it was paid with when that row is
    found, and each other bank row.  *category_of* gives a bank row's
    bookkeeping category (none: no category column)."""
    if category_of is None:
        category_of = lambda row: ("", None)  # noqa: E731
    if labels is None:
        labels = LabelFiles(config=config)
    receipts = list(receipts)
    repeats = later_duplicates(receipts=receipts)
    firsts = [r for r in receipts if id(r) not in repeats]
    rows = list(transactions)
    ids = row_ids(transactions=rows)
    links = ReceiptLinks(receipts=firsts, rows=rows)
    linked: dict[int, list[tuple[Any, str]]] = defaultdict(list)
    items: list[BacklogItem] = []
    for row, row_id in zip(rows, ids):
        receipt = links.receipt_of(row=row)
        if receipt is not None:
            linked[id(receipt)].append((row, row_id))
        else:
            category, rule = category_of(row)
            items.append(
                _row_item(
                    row=row,
                    row_id=row_id,
                    store=store,
                    category=category,
                    rule=rule,
                )
            )
    csv_accounts = csv_account_names(config=config)
    for receipt in firsts:
        items.append(
            _receipt_item(
                config=config,
                receipt=receipt,
                linked=linked.get(id(receipt), []),
                store=store,
                csv_accounts=csv_accounts,
                category_of=category_of,
                labels=labels,
            )
        )
    return items


class LabelFiles:
    """Where each receipt's label is: found once by reading the labels
    folder (a label names its photos)."""

    @typechecked
    def __init__(self, *, config: Any) -> None:
        self._config = config
        self._by_photo: dict[str, str] | None = None
        self.labels_dir: str = config.dir_paths.get_path(
            "receipt_labels_dir", absolute=True
        )
        self.label_name = f"{config.file_names.tui_label_filename}.json"

    @typechecked
    def all(self) -> list[str]:
        """Every label file, also those that are no item."""
        return label_files(
            labels_dir=self.labels_dir, label_name=self.label_name
        )

    def _scan(self) -> dict[str, str]:
        by_photo: dict[str, str] = {}
        for path in glob.glob(
            os.path.join(self.labels_dir, "*", self.label_name)
        ):
            try:
                with open(path, encoding=self._config.csv_encoding) as handle:
                    data = json.load(handle)
            except (OSError, ValueError):
                continue
            photos = data.get("raw_img_filepaths") or (
                [data["raw_img_filepath"]]
                if data.get("raw_img_filepath")
                else []
            )
            if photos:
                by_photo.setdefault(os.path.abspath(photos[0]), path)
        return by_photo

    @typechecked
    def find(self, *, receipt: Any) -> str | None:
        """The label file of *receipt*; None when there is none."""
        if self._by_photo is None:
            self._by_photo = self._scan()
        return self._by_photo.get(os.path.abspath(receipt.raw_img_filepath))


@typechecked
def photos_of(*, config: Any, receipt: Any) -> list[str]:
    """Where the receipt's photo may be: the cropped photo first, then the
    photos as taken."""
    from hledger_config.config.load_config import (
        raw_receipt_img_filepath_to_cropped,
    )

    try:
        cropped = raw_receipt_img_filepath_to_cropped(
            config=config,
            raw_receipt_img_filepath=receipt.raw_img_filepath,
        )
    except Exception:  # a config without the image folders
        cropped = None
    candidates = [cropped] + list(
        getattr(receipt, "raw_img_filepaths", None) or []
    )
    return [str(path) for path in candidates if path]


@typechecked
def categories_file(*, config: Any) -> str:
    try:
        return str(
            config.file_names.get_filepath(
                dir_path_config=config.dir_paths, filename="categories_filename"
            )
        )
    except Exception:  # a config without a categories file
        return ""


@typechecked
def input_files(*, config: Any, config_path: str) -> list[str]:
    """The files the list is read from, the labels aside: when one of them
    changes, the list is read again."""
    paths = [os.path.abspath(config_path), config.categorisation_rules_path()]
    for account_config in config.accounts:
        if account_config.has_input_csv():
            paths.append(
                account_config.get_abs_csv_filepath(
                    dir_paths_config=config.dir_paths
                )
            )
    return paths


@typechecked
def read_list(
    *, config: Any, config_path: str, receipts: list[Any], categories: bool
) -> Snapshot:
    """The list as the finance root has it now.  What the files looked like
    is noted before they are read: a file that changes meanwhile makes the
    list stale, not wrong for ever."""
    labels = LabelFiles(config=config)
    inputs = {
        path: stat_of(path)
        for path in input_files(config=config, config_path=config_path)
    }
    label_stats = {path: stat_of(path) for path in labels.all()}
    store = TransactionTagStore.load(
        path=transaction_tags_file_path(
            root_finance_path=root_of(config=config)
        )
    )
    transactions = [
        transaction
        for transaction, _row in load_transactions_and_rows(config=config)
    ]
    items = build_items(
        config=config,
        receipts=receipts,
        transactions=transactions,
        store=store,
        category_of=rule_categoriser(config=config) if categories else None,
        labels=labels,
    )
    return Snapshot(
        items=items,
        inputs=inputs,
        labels_dir=labels.labels_dir,
        label_name=labels.label_name,
        labels=label_stats,
        encoding=config.csv_encoding,
        complete=categories,
        rules_path=config.categorisation_rules_path(),
        categories_path=categories_file(config=config),
    )


@typechecked
def refresh(*, config_path: str) -> int:
    """Read the list and write it where the screen finds it.  The first
    time, the list is written before the bookkeeping categories are worked
    out (they take longest), then again with them."""
    from hledger_config.config.load_config import load_config
    from hledger_receipt_processing.reading_history.load_receipts_from_dir import (  # noqa: E501
        load_receipts_from_dir,
    )

    config = load_config(config_path=config_path, pre_processed_output_dir=None)
    path = snapshot_path(root=root_of(config=config))
    receipts = load_receipts_from_dir(config=config)
    if read_snapshot(path=path) is None:
        write_snapshot(
            path=path,
            snapshot=read_list(
                config=config,
                config_path=config_path,
                receipts=receipts,
                categories=False,
            ),
        )
    write_snapshot(
        path=path,
        snapshot=read_list(
            config=config,
            config_path=config_path,
            receipts=receipts,
            categories=True,
        ),
    )
    return 0


if __name__ == "__main__":
    sys.exit(refresh(config_path=sys.argv[1]))
