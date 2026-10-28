"""Map a manifest's semantic ``script`` answers to the legacy
``ReceiptDemoValues`` used by the sequential (fallback) demo filler.

The primary representation is :func:`scenarios.harness.answers.to_answers`
(``{question_id: Answer}``, order-independent).  ``ReceiptDemoValues`` is kept
for the fallback filler that drives an *uninstrumented* TUI, and both are
derived from the same manifest through the same resolvers, so they cannot
disagree.
"""

from __future__ import annotations

import yaml

from .answers import (
    account_blocks,
    account_option_index,
    currency_index,
    date_digits,
)
from .manifest import Manifest


def resolve_currency_index(currency: str) -> str:
    """Kept for callers of the old name."""
    return currency_index(currency=currency)


def to_demo_values(manifest: Manifest, config_path: str):
    """Build a ``ReceiptDemoValues`` from *manifest* against *config_path*.

    Imported lazily so the manifest can be read without the gifs automation
    package (and its pexpect dep) being importable.
    """
    from gifs.automation.receipt_editor import ReceiptDemoValues

    with open(config_path, encoding="utf-8") as f:
        config_dict = yaml.safe_load(f)
    s = manifest.script
    shop = s.get("shop", {})
    withdrawal = s.get("withdrawal") or {}
    blocks = account_blocks(script=s)
    first = blocks[0]
    second = blocks[1] if len(blocks) > 1 else None

    def _acct(block) -> str:
        return account_option_index(
            config_dict=config_dict, account=block["account"]
        )

    return ReceiptDemoValues(
        date_digits=date_digits(
            date=str(s["date"]), time=str(s.get("time", "00:00"))
        ),
        is_withdrawal=bool(s.get("is_withdrawal", False)) or bool(withdrawal),
        category=str(s.get("category", "")),
        withdrawal_source_index=(
            account_option_index(
                config_dict=config_dict, account=withdrawal["source_account"]
            )
            if withdrawal
            else ""
        ),
        withdrawal_currency_index=(
            currency_index(currency=str(withdrawal["source_currency"]))
            if withdrawal
            else ""
        ),
        withdrawal_amount=(
            str(withdrawal.get("amount_debited", "")) if withdrawal else ""
        ),
        account_index=_acct(first),
        currency_index=currency_index(currency=str(first["currency"])),
        amount=str(first.get("amount", "")),
        change=str(first.get("change", "0")),
        add_another_account=second is not None,
        atm_fee=str(withdrawal.get("atm_fee", "0")),
        bank_fee=str(withdrawal.get("bank_fee", "0")),
        exchange_rate=str(withdrawal.get("exchange_rate", "")),
        shop_index="0",  # 0 = "manual address" (no history in a fresh run)
        shop_name=str(shop.get("name", "")),
        shop_street=str(shop.get("street", "")),
        shop_house_nr=str(shop.get("house_nr", "")),
        shop_zipcode=str(shop.get("zipcode", "")),
        shop_city=str(shop.get("city", "")),
        shop_country=str(shop.get("country", "")),
        account_index_2=_acct(second) if second else "",
        currency_index_2=(
            currency_index(currency=str(second["currency"])) if second else ""
        ),
        amount_2=str(second.get("amount", "")) if second else "",
        change_2=str(second.get("change", "0")) if second else "0",
        subtotal=str(s.get("subtotal", "")),
        total_tax=str(s.get("total_tax", "")),
    )
