"""The private-AI session: what the root holds before, what it holds after.

``setup`` gives the invented finance root a history to learn from: 42
invented receipts of four shops, answered before, as untidy as a real
shoebox (see ``seed_varied_history`` in
``scenarios/harness/seed_receipts.py``): the same shop name at two
addresses, two shops at one address, a category and a way of paying that
mostly but not always follow the shop, a stain on every fifth photo.  The
real models therefore are right often, not always.  The card story's
Ekoplaza photo is the new receipt, without a label.  ``collect`` reads
back what the real training and the real labelling left on disk.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from scenarios.harness.seed_receipts import (
    LABEL_FILENAME,
    seed_varied_history,
)

HISTORY_COUNT = 42
# The receipt the session labels: the scenario's own photo.
NEW_RECEIPT_STEM = "ekoplaza_card"


def setup(ctx: Any) -> None:
    from gifs.automation.receipt_editor import (
        _precreate_rotation_and_crop_metadata,
    )

    seed_varied_history(root=ctx.root, count=HISTORY_COUNT)
    _stain_new_receipt(ctx)
    write_site_assets()
    # Every photo counts as rotated and cropped already: the labeller goes
    # straight to its questions.
    _precreate_rotation_and_crop_metadata(
        yaml.safe_load(ctx.config.read_text())
    )


# Where the stain lies on the new receipt: over its date and time lines.
STAIN_X, STAIN_Y, STAIN_HALF_HEIGHT = 0.36, 0.281, 15


STAINED_ASSET = "ekoplaza_card_stained"


def write_site_assets() -> None:
    """The stained receipt as the story pages show it:
    ``gifs/assets/receipts/ekoplaza_card_stained.png`` (the scenario's own
    receipt picture with the same stain) and its boxes (the same lines are
    printed in the same places).  Writing it again gives the same bytes."""
    import shutil

    from PIL import Image

    from scenarios.harness.manifest import REPO_ROOT
    from scenarios.harness.seed_receipts import stain_at

    assets = REPO_ROOT / "gifs" / "assets" / "receipts"
    with Image.open(assets / f"{NEW_RECEIPT_STEM}.png") as picture:
        stain_at(
            image=picture, x=STAIN_X, y=STAIN_Y, half_height=STAIN_HALF_HEIGHT
        ).save(assets / f"{STAINED_ASSET}.png", "PNG")
    shutil.copyfile(
        assets / f"{NEW_RECEIPT_STEM}_boxes.json",
        assets / f"{STAINED_ASSET}_boxes.json",
    )


def _stain_new_receipt(ctx: Any) -> None:
    """The new receipt was in a pocket: a stain hides its date.  The local
    AI cannot read what is not there, so its guess for the date is wrong
    and has to be corrected by hand."""
    from PIL import Image

    from scenarios.harness.seed_receipts import stain_at

    for path in (
        ctx.root / "receipt_images_input" / f"{NEW_RECEIPT_STEM}.jpg",
        ctx.root
        / "receipt_images_processed"
        / f"{NEW_RECEIPT_STEM}_cropped.jpg",
    ):
        with Image.open(path) as photo:
            stained = stain_at(
                image=photo, x=STAIN_X, y=STAIN_Y, half_height=STAIN_HALF_HEIGHT
            )
        stained.save(path, "JPEG")


def _labels(ctx: Any) -> list[tuple[Path, dict[str, Any]]]:
    return [
        (path, json.loads(path.read_text()))
        for path in sorted(
            (ctx.root / "receipt_labels").glob(f"*/{LABEL_FILENAME}")
        )
    ]


def _new_label(ctx: Any) -> dict[str, Any] | None:
    for path, label in _labels(ctx):
        if not path.parent.name.startswith("history_"):
            return label
    return None


def _models(ctx: Any) -> list[str]:
    """The names of the models trained in the session's own home folder."""
    names: set[str] = set()
    for folder in (ctx.home / ".hledger-ai").glob("*/models/*"):
        if folder.is_dir() and any(folder.iterdir()):
            names.add(folder.name)
    return sorted(names)


def collect(ctx: Any) -> dict[str, Any]:
    labels = _labels(ctx)
    new_label = _new_label(ctx)
    facts: dict[str, Any] = {
        "receipts_learned_from": len(labels) - (1 if new_label else 0),
        "models": _models(ctx),
        "models_text": ", ".join(_models(ctx)),
        "models_count": len(_models(ctx)),
        "new_receipt_photo": f"{NEW_RECEIPT_STEM}.jpg",
        "new_receipt_labelled": new_label is not None,
        # The questions whose answer the session types in itself; every
        # other answer is the computer's guess, read and accepted.
        "corrected_questions": [
            str(action["first"])
            for step in ctx.session.steps
            for action in step.get("screen") or []
            if "answers" in action and action.get("first")
        ],
    }
    if new_label:
        transaction = new_label["net_bought_items"]["account_transactions"][0]
        facts.update(
            {
                "label_date": new_label["the_date"],
                "label_category": new_label["receipt_category"],
                "label_shop": new_label["shop_identifier"]["name"],
                "label_account": transaction["account"]["bank"],
                "label_amount": f"{transaction['tendered_amount_out']:g}",
                "label_tax": f"{new_label['total_tax']:g}",
            }
        )
    return facts
