"""``c`` in ``--tag-backlog``: another bookkeeping category for a line.

What the journal books for a line decides where the change is made:

- a cash receipt books its own category: the "receipt_category" of its
  label is changed;
- a bank row (also the row a receipt was paid with) is booked by the one
  rule of categorisation_rules.yaml that matches it: either the rule gets
  the other category, for every line it books, or the line gets a rule of
  its own (hledger_core.categorisation.rules.one_row).

This module belongs to the screen's own process: nothing slow is imported.
"""

from __future__ import annotations

from typing import Any, Callable

from hledger_core.tag_backlog import BacklogItem
from typeguard import typechecked

from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    SEVERAL_RULES,
    Snapshot,
    stat_of,
    write_label_category,
)

# What makes two bank rows the same row to a rule made for one of them.
TWIN_FIELDS = (
    "direction",
    "date",
    "amount",
    "own_account",
    "payee",
    "description",
    "counter_account",
)


def _source(item: BacklogItem) -> dict[str, Any]:
    return item.source if isinstance(item.source, dict) else {}


def _twin_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row.get(name) for name in TWIN_FIELDS)


class CategoryChanger:
    """The categories there are, and another one for a line."""

    @typechecked
    def __init__(
        self,
        *,
        snapshot_of: Callable[[], Snapshot | None],
        items_of: Callable[[], list[BacklogItem]],
    ) -> None:
        self._snapshot_of = snapshot_of
        self._items_of = items_of

    def _snapshot(self) -> Snapshot:
        snapshot = self._snapshot_of()
        if snapshot is None:
            raise ValueError("the list is not read yet")
        return snapshot

    def _category_store(self) -> Any:
        from tui_labeller.categories.category_store import CategoryStore
        from tui_labeller.categories.category_yaml import load_categories

        path = self._snapshot().categories_path
        if not path:
            raise ValueError("the config names no categories file")
        return CategoryStore(
            hierarchy=load_categories(yaml_path=path), yaml_path=path
        )

    @typechecked
    def categories(self) -> list[str]:
        """Every category of categories.yaml."""
        return sorted(self._category_store().paths())

    @typechecked
    def add_category(self, *, path: str) -> str:
        """A new category, into categories.yaml; the path as it is kept."""
        store = self._category_store()
        plan = store.plan_addition(parent="", text=path)
        if plan.error is not None:
            raise ValueError(plan.error)
        store.add(path=plan.full_path)
        return plan.full_path

    @typechecked
    def problem(self, *, item: BacklogItem) -> str:
        """Why *item*'s category cannot be changed here; "" when it can."""
        source = _source(item)
        if not item.has_row:
            return "" if source.get("label") else "This receipt has no label."
        if item.category == SEVERAL_RULES:
            return (
                "Several rules match this line: hledger_preprocessor"
                " --categorise-transactions sorts that out."
            )
        if not source.get("row"):
            return "This line cannot be read by the rules."
        return ""

    @typechecked
    def lines_of_rule(self, *, item: BacklogItem) -> int:
        """How many lines the rule of *item* books (0: it has no rule)."""
        rule = _source(item).get("rule")
        if rule is None or not item.has_row:
            return 0
        return sum(
            1
            for other in self._items_of()
            if other.has_row and _source(other).get("rule") == rule
        )

    @typechecked
    def change(
        self, *, item: BacklogItem, category: str, whole_rule: bool
    ) -> None:
        """Give *item* the category; with *whole_rule*, every line its rule
        books.  Raises (ValueError, OSError) when it cannot be done."""
        problem = self.problem(item=item)
        if problem:
            raise ValueError(problem)
        snapshot = self._snapshot()
        source = _source(item)
        if not item.has_row:
            label = source["label"]
            write_label_category(
                label_filepath=label,
                category=category,
                encoding=snapshot.encoding,
            )
            snapshot.labels[label] = stat_of(label)
            item.category = category
            return
        self._change_rule(
            snapshot=snapshot,
            item=item,
            category=category,
            whole_rule=whole_rule,
        )

    def _change_rule(
        self,
        *,
        snapshot: Snapshot,
        item: BacklogItem,
        category: str,
        whole_rule: bool,
    ) -> None:
        from hledger_core.categorisation.rules import RowView, RuleStore
        from hledger_core.categorisation.rules.one_row import (
            give_own_rule,
            retarget,
        )

        path = snapshot.rules_path
        if not path:
            raise ValueError("the list does not say where the rules are")
        if stat_of(path) != snapshot.inputs.get(path):
            raise ValueError(
                "the rules changed since the list was read: start again"
            )
        store = RuleStore.load(path=path)
        source = _source(item)
        rule = source.get("rule")
        rows = [other for other in self._items_of() if other.has_row]
        if whole_rule and rule is not None:
            retarget(store=store, rule_id=rule, target=category)
            changed = [o for o in rows if _source(o).get("rule") == rule]
            new_rule = rule
        else:
            new_rule = give_own_rule(
                store=store, row=RowView(**source["row"]), target=category
            ).id
            key = _twin_key(source["row"])
            changed = [
                o
                for o in rows
                if _source(o).get("row") and _twin_key(_source(o)["row"]) == key
            ]
        store.save()
        snapshot.inputs[path] = stat_of(path)
        for other in changed:
            other.category = category
            _source(other)["rule"] = new_rule
