"""Resolve a manifest's semantic answers to TUI inputs keyed by question id.

The TUI (tui-image-labeller) gives every question a stable ``question_id`` and,
while recording, announces the focused question through an invisible focus
marker.  The demo driver therefore never needs to know the question ORDER: it
looks up the answer for whatever question has focus in the mapping built here.

Vertical choices are resolved against the exact option list the TUI shows:
accounts as the sorted unique ``holder:bank:type`` strings (the same set
``AccountQuestions.belongs_to_options`` builds), currencies in ``Currency``
enum order.  A wrong index therefore surfaces as a failing ``expect:`` in the
scenario test, never as a silently wrong demo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml
from typeguard import typechecked

from .manifest import Manifest

# How an answer is keyed in:
#   date       digits over the YYYY-MM-DD HH:MM mask (auto-advances)
#   text       the value, then Enter
#   float      the value ("" skips), then Enter
#   vertical   the option index, then Enter
#   horizontal the choice label: letter shortcut (y/n) or Right x n + Enter
#   done       Enter on the terminator
KIND_DATE = "date"
KIND_TEXT = "text"
KIND_FLOAT = "float"
KIND_VERTICAL = "vertical"
KIND_HORIZONTAL = "horizontal"
KIND_DONE = "done"

# Choices of the "No unique CSV match" widget, in the TUI's order
# (reconfiguration.make_match_choice_question in tui-image-labeller).
MATCH_CHOICE_OPTIONS = ["Correct amounts/dates", "Enter matching CLI"]


@dataclass(frozen=True)
class Answer:
    """One scripted TUI answer: how to type it and what to type."""

    kind: str
    value: str


@typechecked
def tui_account_options(*, config_dict: dict[str, Any]) -> list[str]:
    """The option list the TUI shows for account questions.

    ``AccountQuestions`` builds ``sorted(set(csv accounts + wallet accounts))``
    of ``holder:bank:type`` strings, so several wallets of one type collapse
    into a single option (US-2b.3: EUR/GBP/GOLD/SILVER wallets become one
    ``at:wallet:physical`` entry).
    """
    options = {
        f"{a['account_holder']}:{a['bank']}:{a['account_type']}"
        for a in config_dict.get("account_configs", [])
    }
    return sorted(options)


@typechecked
def account_option_index(
    *, config_dict: dict[str, Any], account: dict[str, str]
) -> str:
    """Index of ``{bank, account_type}`` in :func:`tui_account_options`."""
    matches = [
        a
        for a in config_dict.get("account_configs", [])
        if a.get("bank") == account["bank"]
        and a.get("account_type") == account["account_type"]
    ]
    if not matches:
        raise ValueError(
            f"Account {account} not in the config's account_configs"
        )
    option = (
        f"{matches[0]['account_holder']}:{account['bank']}:"
        f"{account['account_type']}"
    )
    return str(tui_account_options(config_dict=config_dict).index(option))


@typechecked
def currency_index(*, currency: str) -> str:
    """Position of *currency* in the ``Currency`` enum (the TUI's list)."""
    from hledger_core.Currency import Currency

    for i, member in enumerate(Currency):
        if member.name == currency:
            return str(i)
    raise ValueError(f"Unknown currency {currency!r}")


@typechecked
def horizontal_option_index(*, question_id: str, value: str) -> int:
    """Position of *value* among a horizontal question's choices (used when the
    choice has no single-letter shortcut, e.g. the match choice)."""
    if question_id == "match_choice":
        return MATCH_CHOICE_OPTIONS.index(value)
    raise ValueError(
        f"No option table for horizontal question {question_id!r}; "
        "y/n questions are answered with their letter shortcut"
    )


@typechecked
def date_digits(*, date: str, time: str = "00:00") -> str:
    """``2025-01-15`` + ``10:30`` -> ``202501151030`` (digits only)."""
    return "".join(ch for ch in f"{date} {time}" if ch.isdigit())


@typechecked
def account_blocks(*, script: dict[str, Any]) -> list[dict[str, Any]]:
    """``script.accounts`` or the legacy single ``account``/``currency``/...

    Each block: ``{account: {bank, account_type}, currency, amount, change}``.
    A second block whose ``change`` exceeds its ``amount`` is a return
    (US-2b.5): the TUI files it under ``net_returned_items``.
    """
    if script.get("accounts"):
        return [dict(block) for block in script["accounts"]]
    return [
        {
            "account": script["account"],
            "currency": script["currency"],
            "amount": script.get("amount", ""),
            "change": script.get("change", "0"),
        }
    ]


@typechecked
def to_answers(*, manifest: Manifest, config_path: str) -> dict[str, Answer]:
    """Build ``{question_id: Answer}`` for *manifest* against *config_path*."""
    with open(config_path, encoding="utf-8") as f:
        config_dict = yaml.safe_load(f)
    script = manifest.script
    answers: dict[str, Answer] = {}

    answers["date"] = Answer(
        KIND_DATE,
        date_digits(
            date=str(script["date"]), time=str(script.get("time", "00:00"))
        ),
    )
    withdrawal = script.get("withdrawal") or {}
    is_withdrawal = bool(script.get("is_withdrawal", False)) or bool(withdrawal)
    answers["is_withdrawal"] = Answer(
        KIND_HORIZONTAL, "y" if is_withdrawal else "n"
    )
    if script.get("category"):
        answers["category"] = Answer(KIND_TEXT, str(script["category"]))

    if withdrawal:
        answers["withdrawal_source"] = Answer(
            KIND_VERTICAL,
            account_option_index(
                config_dict=config_dict, account=withdrawal["source_account"]
            ),
        )
        answers["withdrawal_currency"] = Answer(
            KIND_VERTICAL,
            currency_index(currency=str(withdrawal["source_currency"])),
        )
        answers["withdrawal_amount"] = Answer(
            KIND_FLOAT, str(withdrawal["amount_debited"])
        )
        answers["atm_fee"] = Answer(
            KIND_FLOAT, str(withdrawal.get("atm_fee", "0"))
        )
        answers["bank_fee"] = Answer(
            KIND_FLOAT, str(withdrawal.get("bank_fee", "0"))
        )
        if withdrawal.get("exchange_rate") not in (None, ""):
            answers["exchange_rate"] = Answer(
                KIND_FLOAT, str(withdrawal["exchange_rate"])
            )

    blocks = account_blocks(script=script)
    for i, block in enumerate(blocks):
        suffix = "" if i == 0 else f"_{i + 1}"
        answers[f"bank_account{suffix}"] = Answer(
            KIND_VERTICAL,
            account_option_index(
                config_dict=config_dict, account=block["account"]
            ),
        )
        answers[f"currency{suffix}"] = Answer(
            KIND_VERTICAL, currency_index(currency=str(block["currency"]))
        )
        answers[f"amount{suffix}"] = Answer(
            KIND_FLOAT, str(block.get("amount", ""))
        )
        answers[f"change{suffix}"] = Answer(
            KIND_FLOAT, str(block.get("change", "0"))
        )
        answers[f"add_another{suffix}"] = Answer(
            KIND_HORIZONTAL, "y" if i < len(blocks) - 1 else "n"
        )

    mismatch = script.get("mismatch") or {}
    if mismatch:
        answers["match_choice"] = Answer(
            KIND_HORIZONTAL, str(mismatch.get("choice", "Enter matching CLI"))
        )

    answers["address_selector"] = Answer(KIND_VERTICAL, "0")  # manual address
    shop = script.get("shop", {})
    for key in ("name", "street", "house_nr", "zipcode", "city", "country"):
        answers[f"shop_{key}"] = Answer(KIND_TEXT, str(shop.get(key, "")))
    answers["subtotal"] = Answer(KIND_FLOAT, str(script.get("subtotal", "")))
    answers["total_tax"] = Answer(KIND_FLOAT, str(script.get("total_tax", "")))
    answers["done"] = Answer(KIND_DONE, "yes")
    return answers
