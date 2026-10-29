"""Plain-language values derived from a scenario run's facts.

``run_scenario.build_facts`` exposes what the real label says: the money
handed over, the change, the accounts.  The site shows those facts to people
who do not know bookkeeping words, so it needs them as plain values: the price
actually paid (handed over minus change), money with its symbol, "your wallet"
instead of "wallet physical", "1 euro = 0.8511 pounds".

These are presentation values computed when the DAG overlay and the page are
built.  They are not stored in the run record, so its fingerprint (which every
recording carries) does not change when the wording does.

The TUI captions (``question_captions.yaml``) are filled from the same values:
one plain question per TUI question id, shown beside the highlighted receipt
line while the demo video is on that question.
"""

from __future__ import annotations

import re
from datetime import date as Date
from pathlib import Path
from typing import Any

import yaml
from typeguard import typechecked

from .manifest import REPO_ROOT

CAPTIONS_FILE = REPO_ROOT / "user_stories" / "dag" / "question_captions.yaml"

CURRENCY_SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "$", "JPY": "¥"}
# (one, many) — "1 euro", "100 euros".
CURRENCY_NAMES = {
    "EUR": ("euro", "euros"),
    "GBP": ("pound", "pounds"),
    "USD": ("dollar", "dollars"),
    "JPY": ("yen", "yen"),
    "CHF": ("Swiss franc", "Swiss francs"),
    "BTC": ("bitcoin", "bitcoin"),
}
MONTHS = (
    "January February March April May June July August September October "
    "November December"
).split()
# The receipt slip prints CARD for these account types, CASH otherwise
# (gifs/automation/receipt_renderer.py uses the same rule).
CARD_ACCOUNT_TYPES = ("checking", "savings")
PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


@typechecked
def money(*, amount: float, currency: str) -> str:
    """``€5``, ``€42.17``, ``£100``, ``0.0025 BTC``.

    Money with a symbol: whole amounts without decimals, others with two.
    Other units (crypto, grams) keep their real precision.
    """
    symbol = CURRENCY_SYMBOLS.get(currency)
    if not symbol:
        return f"{amount:g} {currency}"
    rounded = round(amount, 2)
    text = (
        f"{abs(rounded):.0f}"
        if float(rounded).is_integer()
        else f"{abs(rounded):.2f}"
    )
    sign = "-" if rounded < 0 else ""
    return f"{sign}{symbol}{text}"


@typechecked
def currency_name(*, code: str, many: bool) -> str:
    """``euro``/``euros`` for EUR; unknown codes stay as the code."""
    one, plural = CURRENCY_NAMES.get(code, (code, code))
    return plural if many else one


@typechecked
def is_card(*, account_type: str) -> bool:
    """True when the receipt slip prints CARD for this account type."""
    return account_type in CARD_ACCOUNT_TYPES


@typechecked
def account_words(*, bank: str, account_type: str) -> str:
    """``your wallet`` or ``your Triodos checking account``."""
    if account_type == "physical":
        return "your wallet"
    return f"your {bank.capitalize()} {account_type} account"


@typechecked
def pay_method(*, account_type: str) -> str:
    """``by card`` or ``with cash``, the way the receipt slip shows it."""
    return "by card" if is_card(account_type=account_type) else "with cash"


@typechecked
def date_words(*, iso_date: str) -> str:
    """``2025-02-10`` -> ``10 February 2025`` (no locale dependence)."""
    day = Date.fromisoformat(iso_date)
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


@typechecked
def _words(*, part: str) -> str:
    return part.replace("_", " ").strip()


@typechecked
def _payment_facts(*, facts: dict[str, Any], suffix: str) -> dict[str, str]:
    currency = str(facts[f"currency{suffix}"])
    handed = float(facts[f"amount{suffix}"])
    change = float(facts[f"change{suffix}"])
    account_type = str(facts[f"account_type{suffix}"])
    return {
        f"paid{suffix}": money(amount=handed - change, currency=currency),
        f"handed_over{suffix}": money(amount=handed, currency=currency),
        f"change_back{suffix}": money(amount=change, currency=currency),
        f"account_words{suffix}": account_words(
            bank=str(facts[f"account_bank{suffix}"]),
            account_type=account_type,
        ),
        f"pay_method{suffix}": pay_method(account_type=account_type),
        f"currency_one{suffix}": currency_name(code=currency, many=False),
        f"currency_many{suffix}": currency_name(code=currency, many=True),
    }


@typechecked
def display_facts(*, facts: dict[str, Any]) -> dict[str, str]:
    """Plain values for templates, computed from a run record's ``facts``.

    Only facts the real run produced are used; a value whose inputs are
    missing is simply absent, so a template that needs it fails loudly.
    """
    out: dict[str, str] = {}
    if facts.get("date"):
        out["date_words"] = date_words(iso_date=str(facts["date"]))
    category = str(facts.get("category") or "")
    if category:
        parts = category.split(":")
        out["category_top"] = _words(part=parts[0])
        out["category_leaf"] = _words(part=parts[-1])
    is_withdrawal = "debited_amount" in facts
    for suffix in ("", "_2", "_3"):
        if f"amount{suffix}" in facts and f"change{suffix}" in facts:
            out.update(_payment_facts(facts=facts, suffix=suffix))
    if not is_withdrawal and facts.get("returned_amount"):
        currency = str(facts["returned_currency"])
        returned = float(facts["returned_amount"])
        paid = float(facts["amount"]) - float(facts["change"])
        out["returned_money"] = money(amount=returned, currency=currency)
        if currency == facts.get("currency"):
            out["spent"] = money(amount=paid - returned, currency=currency)
    if not is_withdrawal and facts.get("amount_2") is not None:
        if facts.get("currency_2") == facts.get("currency"):
            total = sum(
                float(facts[f"amount{s}"]) - float(facts[f"change{s}"])
                for s in ("", "_2")
            )
            out["paid_total"] = money(
                amount=total, currency=str(facts["currency"])
            )
    if is_withdrawal:
        source = str(facts["debited_currency"])
        out["debited_money"] = money(
            amount=float(facts["debited_amount"]), currency=source
        )
        out["debited_currency_one"] = currency_name(code=source, many=False)
        out["debited_currency_many"] = currency_name(code=source, many=True)
        out["source_account_words"] = account_words(
            bank=str(facts["source_bank"]),
            account_type=str(facts["source_account_type"]),
        )
        if facts.get("bank_fee") not in (None, ""):
            out["bank_fee_money"] = money(
                amount=float(facts["bank_fee"]), currency=source
            )
        target = str(facts.get("withdrawn_currency") or "")
        if target and facts.get("withdrawn_amount") not in (None, ""):
            out["withdrawn_money"] = money(
                amount=float(facts["withdrawn_amount"]), currency=target
            )
            out["withdrawn_currency_one"] = currency_name(
                code=target, many=False
            )
            out["withdrawn_currency_many"] = currency_name(
                code=target, many=True
            )
            if facts.get("atm_fee") not in (None, ""):
                out["atm_fee_money"] = money(
                    amount=float(facts["atm_fee"]), currency=target
                )
            if facts.get("exchange_rate") not in (None, ""):
                # The TUI asks "Exchange rate (1 source = X destination)".
                out["rate_words"] = (
                    f"1 {out['debited_currency_one']} = "
                    f"{facts['exchange_rate']} {out['withdrawn_currency_many']}"
                )
        if facts.get("destination_bank"):
            out["destination_account_words"] = account_words(
                bank=str(facts["destination_bank"]),
                account_type=str(facts.get("destination_account_type", "")),
            )
    return out


@typechecked
def fill(*, template: str, values: dict[str, Any]) -> str:
    """``str.format`` with a clear error naming the missing value."""
    try:
        return template.format(**values)
    except KeyError as e:
        raise KeyError(
            f"Template {template!r} needs {e}, which this run does not "
            f"provide. Available: {sorted(values)}"
        ) from None


@typechecked
def load_captions(*, path: Path = CAPTIONS_FILE) -> dict[str, Any]:
    """The hand-written caption file (see its header for the format)."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@typechecked
def caption_for(
    *,
    question_id: str,
    values: dict[str, Any],
    captions: dict[str, Any],
) -> str | None:
    """Plain caption for one TUI question, or ``None`` when none is written.

    A cash-machine slip (``values`` has ``debited_money``) uses the
    ``withdrawal`` wording where one exists.  A numbered repeat such as
    ``amount_3`` that has no wording of its own uses the ``repeat`` template
    around the base question's caption.
    """
    is_withdrawal = "debited_money" in values
    if is_withdrawal and question_id in captions.get("withdrawal", {}):
        return fill(template=captions["withdrawal"][question_id], values=values)
    if question_id in captions.get("captions", {}):
        return fill(template=captions["captions"][question_id], values=values)
    m = re.fullmatch(r"(\w+?)_(\d+)", question_id)
    if m and m.group(1) in captions.get("captions", {}):
        base = caption_for(
            question_id=m.group(1), values=values, captions=captions
        )
        return fill(
            template=captions["repeat"],
            values={"n": m.group(2), "caption": base},
        )
    return None


@typechecked
def captions_for_run(
    *,
    facts: dict[str, Any],
    question_ids: list[str],
    captions: dict[str, Any] | None = None,
) -> dict[str, str]:
    """``{question_id: caption}`` for the questions a recording asked.

    Raises ``KeyError`` when a question has no caption or its caption needs a
    value this run does not have — the page must never show a wrong or
    empty explanation.
    """
    captions = load_captions() if captions is None else captions
    values: dict[str, Any] = {**facts, **display_facts(facts=facts)}
    out: dict[str, str] = {}
    for question_id in question_ids:
        text = caption_for(
            question_id=question_id, values=values, captions=captions
        )
        if text is None:
            raise KeyError(
                f"TUI question {question_id!r} has no plain caption; add one "
                f"to {CAPTIONS_FILE.relative_to(REPO_ROOT)}"
            )
        out[question_id] = text
    return out
