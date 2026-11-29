"""The list of ``--tag-backlog`` as it was read last time, kept in the
finance root so the screen is there at once.

Reading the receipts, the bank CSVs and the rules takes many seconds;
the screen starts from this file instead and the list is read again in
another process only when something it was read from has changed (the
config, a CSV, the rules, a label).

What the file says about tags is never the last word: a bank row's tags
come from transaction_tags.yaml, a receipt's from its label whenever the
label was written after the file (``refresh_tags``).

This module is read by the screen's own process, which has to start fast:
it imports nothing heavy.
"""

from __future__ import annotations

import glob
import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, List, Optional

from hledger_core.tag_backlog import KIND_BANK, BacklogItem
from hledger_core.tagging import stated_traceability, user_tags
from hledger_core.transaction_tags import ROW_PREFIX, TransactionTagStore
from typeguard import typechecked

SNAPSHOT_FILENAME = ".tag_backlog_items.json"
VERSION = 2
# The category of a bank row that no rule, or more than one, matches.
NO_RULE = "(no rule)"
SEVERAL_RULES = "(several rules)"
# (modification time in ns, size): what a file looked like when it was read.
Stat = Optional[List[int]]


@typechecked
def snapshot_path(*, root: str) -> str:
    return os.path.join(root, SNAPSHOT_FILENAME)


def stat_of(path: str) -> Stat:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return [found.st_mtime_ns, found.st_size]


@typechecked
def label_files(*, labels_dir: str, label_name: str) -> list[str]:
    """Every label file of the labels folder."""
    return sorted(glob.glob(os.path.join(labels_dir, "*", label_name)))


@dataclass
class Snapshot:
    items: list[BacklogItem]
    # The files the list was read from (config, CSVs, rules) as they were.
    inputs: dict[str, Stat] = field(default_factory=dict)
    labels_dir: str = ""
    label_name: str = ""
    # Every label file as it was (also labels that are no item).
    labels: dict[str, Stat] = field(default_factory=dict)
    encoding: str = "utf-8"
    # False while the bookkeeping categories are still being worked out.
    complete: bool = True
    # Where a category is changed: the rules of the bank rows, and the
    # categories there are.
    rules_path: str = ""
    categories_path: str = ""


def _item_to_dict(item: BacklogItem) -> dict[str, Any]:
    return {
        "id": item.item_id,
        "day": item.day.isoformat(),
        "amount": item.amount,
        "currency": item.currency,
        "title": item.title,
        "kind": item.kind,
        "accounts": list(item.accounts),
        "category": item.category,
        "tags": list(item.tags),
        "traceable": item.traceable,
        "default_traceable": item.default_traceable,
        "default_reason": item.default_reason,
        "note": item.note,
        "other_ids": list(item.other_ids),
        "source": item.source,
    }


def _item_from_dict(data: dict[str, Any]) -> BacklogItem:
    return BacklogItem(
        item_id=data["id"],
        day=date.fromisoformat(data["day"]),
        amount=float(data["amount"]),
        currency=data["currency"],
        title=data["title"],
        kind=data["kind"],
        accounts=tuple(data.get("accounts") or ()),
        category=data.get("category") or "",
        tags=list(data.get("tags") or []),
        traceable=data.get("traceable"),
        default_traceable=bool(data.get("default_traceable")),
        default_reason=data.get("default_reason") or "",
        note=data.get("note") or "",
        other_ids=tuple(data.get("other_ids") or ()),
        source=data.get("source"),
    )


@typechecked
def write_snapshot(*, path: str, snapshot: Snapshot) -> None:
    """Written beside *path* first, so a reader never sees half a file."""
    data = {
        "version": VERSION,
        "complete": snapshot.complete,
        "inputs": snapshot.inputs,
        "labels_dir": snapshot.labels_dir,
        "label_name": snapshot.label_name,
        "labels": snapshot.labels,
        "encoding": snapshot.encoding,
        "rules_path": snapshot.rules_path,
        "categories_path": snapshot.categories_path,
        "items": [_item_to_dict(item) for item in snapshot.items],
    }
    handle_number, temporary = tempfile.mkstemp(
        dir=os.path.dirname(path), prefix=".tag_backlog.", suffix=".json"
    )
    try:
        with os.fdopen(handle_number, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise


@typechecked
def read_snapshot(*, path: str) -> Snapshot | None:
    """None when there is no file, or none this program can read."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return None
        return Snapshot(
            items=[_item_from_dict(one) for one in data["items"]],
            inputs=dict(data.get("inputs") or {}),
            labels_dir=data.get("labels_dir") or "",
            label_name=data.get("label_name") or "",
            labels=dict(data.get("labels") or {}),
            encoding=data.get("encoding") or "utf-8",
            complete=bool(data.get("complete", True)),
            rules_path=data.get("rules_path") or "",
            categories_path=data.get("categories_path") or "",
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


@typechecked
def is_stale(*, snapshot: Snapshot) -> bool:
    """Whether something the list was read from changed since: a file is
    not what it was, a label came or went.  An unfinished list is stale."""
    if not snapshot.complete:
        return True
    for path, was in snapshot.inputs.items():
        if stat_of(path) != was:
            return True
    now = label_files(
        labels_dir=snapshot.labels_dir, label_name=snapshot.label_name
    )
    if set(now) != set(snapshot.labels):
        return True
    return any(stat_of(path) != snapshot.labels[path] for path in now)


@typechecked
def label_tags_of(*, label_filepath: str, encoding: str) -> list[str]:
    """The tags a label file holds (the traceability words too)."""
    with open(label_filepath, encoding=encoding) as handle:
        data = json.load(handle)
    return [str(tag) for tag in (data.get("tags") or [])]


@typechecked
def receipt_tags(
    *,
    label_tags: Iterable[str],
    row_ids: Iterable[str],
    store: TransactionTagStore,
) -> tuple[list[str], bool | None]:
    """A receipt's tags and traceability: its label's, and what was said
    about its bank rows before they were linked to it."""
    words = list(label_tags)
    tags = user_tags(tags=words)
    traceable = stated_traceability(tags=words)
    for row_id in row_ids:
        said = store.row(row_id=row_id)
        if said is None:
            continue
        tags += [tag for tag in said.tags if tag not in tags]
        if traceable is None:
            traceable = said.traceable
    return tags, traceable


@typechecked
def refresh_tags(*, snapshot: Snapshot, store: TransactionTagStore) -> None:
    """Give every item the tags that hold now: a bank row's from *store*,
    a receipt's from its label, read again when the label was written
    after the snapshot."""
    for item in snapshot.items:
        if item.kind == KIND_BANK:
            said = store.row(row_id=item.item_id[len(ROW_PREFIX) :])
            item.tags = list(said.tags) if said else []
            item.traceable = said.traceable if said else None
            continue
        source = item.source if isinstance(item.source, dict) else {}
        label = source.get("label")
        if label and stat_of(label) != snapshot.labels.get(label):
            try:
                source["label_tags"] = label_tags_of(
                    label_filepath=label, encoding=snapshot.encoding
                )
                snapshot.labels[label] = stat_of(label)
            except (OSError, ValueError):
                pass  # a label that is gone: the list is read again
        item.tags, item.traceable = receipt_tags(
            label_tags=source.get("label_tags") or [],
            row_ids=[other[len(ROW_PREFIX) :] for other in item.other_ids],
            store=store,
        )


@typechecked
def write_label_tags(
    *, label_filepath: str, tags: list[str], encoding: str
) -> None:
    """Set the "tags" of a label file; the rest of the file stays as it is
    (written as the labeller writes labels: json, indent 4)."""
    with open(label_filepath, encoding=encoding) as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{label_filepath}: not a receipt label")
    data["tags"] = list(tags)
    _write_label(label_filepath=label_filepath, data=data, encoding=encoding)


@typechecked
def write_label_category(
    *, label_filepath: str, category: str, encoding: str
) -> None:
    """Set the "receipt_category" of a label file; the rest stays."""
    with open(label_filepath, encoding=encoding) as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{label_filepath}: not a receipt label")
    data["receipt_category"] = category
    _write_label(label_filepath=label_filepath, data=data, encoding=encoding)


def _write_label(
    *, label_filepath: str, data: dict[str, Any], encoding: str
) -> None:
    directory = os.path.dirname(label_filepath)
    handle_number, temporary = tempfile.mkstemp(
        dir=directory, prefix=".label.", suffix=".json"
    )
    try:
        with os.fdopen(handle_number, "w", encoding=encoding) as stream:
            json.dump(data, stream, indent=4)
        os.replace(temporary, label_filepath)
    except BaseException:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise
