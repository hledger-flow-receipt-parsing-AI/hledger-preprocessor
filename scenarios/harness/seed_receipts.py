"""Invented receipts for runs that need a labelled history.

The local AI learns from receipts that were labelled before.  A demo or a
test has no such history, so this module writes one: labels derived from
the label the US-2b.1 scenario's real labeller run wrote
(``scenarios/_runs/us_2b_1.run.json``), each with a receipt photo drawn by
the scenario's own receipt renderer.  Everything is invented: shops,
dates, amounts.

Used by ``test/scenarios/test_ai_suggestions_real_tui.py`` (and the
highlight window driver) and by the ``train_and_suggest`` session
(``scenarios/sessions/train_and_suggest.py``).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .manifest import RUNS_DIR

TEMPLATE_RUN = RUNS_DIR / "us_2b_1.run.json"
LABEL_FILENAME = "receipt_image_to_obj_label.json"


def template_label(*, root: Path) -> dict[str, Any]:
    """The label of the US-2b.1 scenario's real run, as it reads in *root*."""
    record = TEMPLATE_RUN.read_text()
    label: dict[str, Any] = json.loads(record.replace("<ROOT>", str(root)))[
        "label"
    ]
    return label


def write_receipt_photo(
    *, root: Path, stem: str, label: dict[str, Any]
) -> Path:
    """Draw the receipt *label* describes and save it as the photo
    ``<stem>.jpg`` with its cropped copy; returns the photo's path."""
    from gifs.automation.receipt_renderer import render, view_from_label

    raw = root / "receipt_images_input" / f"{stem}.jpg"
    image, _ = render(view=view_from_label(label=label))
    image.convert("RGB").save(raw, "JPEG")
    image.convert("RGB").save(
        root / "receipt_images_processed" / f"{stem}_cropped.jpg", "JPEG"
    )
    return raw


def seed_labelled_receipts(*, root: Path, count: int) -> None:
    """Invented history: card payments at the scenario's shop and cash
    payments at a bike repair shop, each with a rendered receipt photo."""
    template = template_label(root=root)
    for index in range(count):
        label = copy.deepcopy(template)
        day, hour, minute = index % 13 + 1, 9 + index % 9, 7 * index % 60
        moment = f"2025-01-{day:02d}T{hour:02d}:{minute:02d}:00"
        paid = round(11.35 + 3.17 * index, 2)
        transaction = label["net_bought_items"]["account_transactions"][0]
        if index % 2 == 1:  # a bike repair at another shop
            label["receipt_category"] = "repairs:bike"
            label["net_bought_items"]["description"] = "repairs:bike"
            label["shop_identifier"]["name"] = "Fietsenmaker Jansen"
            label["shop_identifier"]["address"].update(
                {"street": "Spaakweg", "house_nr": "4", "zipcode": "1234AB"}
            )
        # Cash at either shop: the shop must not give the payment away, so
        # the account can only be told from the receipt's payment lines.
        if index % 3 == 2:
            transaction["account"].update(
                {"bank": "wallet", "account_type": "physical"}
            )
            transaction["tendered_amount_out"] = 100.0
            transaction["change_returned"] = round(100.0 - paid, 2)
        else:
            transaction["tendered_amount_out"] = paid
            transaction["change_returned"] = 0.0
        label["total_tax"] = round(paid * 0.21 / 1.21, 2)
        for holder in (label, label["net_bought_items"], transaction):
            holder["the_date"] = moment
        stem = f"history_{index:02d}"
        raw = write_receipt_photo(root=root, stem=stem, label=label)
        label["raw_img_filepaths"] = [str(raw)]
        label.pop("raw_img_filepath", None)
        folder = root / "receipt_labels" / stem
        folder.mkdir(parents=True)
        (folder / LABEL_FILENAME).write_text(json.dumps(label, indent=4))


# ---------------------------------------------------------------------------
# A history as untidy as a real shoebox
# ---------------------------------------------------------------------------
# (name, street, house number, zipcode): four invented shops.  Two of them
# share a name (two branches), two share an address (a coffee bar inside the
# bike shop), so a name does not give the address away and an address does
# not give the shop away.
EKOPLAZA = ("Ekoplaza", "Groenerstraat", "89", "7898BA")
EKOPLAZA_MARKT = ("Ekoplaza", "Marktplein", "2", "7898BC")
BIKE_SHOP = ("Fietsenmaker Jansen", "Spaakweg", "4", "1234AB")
COFFEE_BAR = ("Koffiebar Jansen", "Spaakweg", "4", "1234AB")
# What was bought where, how it was paid and whether the subtotal was
# filled in, receipt after receipt: mostly as one would expect, now and then
# not (a coffee at the grocer's counter, groceries paid in cash, a bike
# repair paid by card).
_VARIED_PATTERN = (
    # (shop, category, cash?, subtotal filled in?)
    (EKOPLAZA, "groceries:ekoplaza", False, False),
    (BIKE_SHOP, "repairs:bike", True, True),
    (EKOPLAZA, "groceries:ekoplaza", False, False),
    (COFFEE_BAR, "food:coffee", True, False),
    (EKOPLAZA_MARKT, "groceries:ekoplaza", False, False),
    (EKOPLAZA, "groceries:ekoplaza", False, True),
    (EKOPLAZA, "groceries:ekoplaza", True, False),
    (BIKE_SHOP, "repairs:bike", True, True),
    (EKOPLAZA, "groceries:ekoplaza", False, False),
    (COFFEE_BAR, "food:coffee", True, False),
    (EKOPLAZA, "food:coffee", False, False),
    (EKOPLAZA, "groceries:ekoplaza", False, False),
    (COFFEE_BAR, "food:restaurant", False, True),
    (BIKE_SHOP, "repairs:bike", False, False),
)
# Every so many receipts has a stain over one of its printed lines.
STAIN_EVERY = 5


def _stain(*, image: Any, index: int, on_payment: bool) -> Any:
    """A coffee stain over about one printed line of the receipt.  A
    receipt paid in cash sat in the wallet with the coins: its stain is
    over the lines that say what was handed over and given back.  On the
    others it lands on a line that depends on the receipt's number, so
    different receipts lose different lines."""
    if on_payment:
        return stain_at(image=image, x=0.7, y=0.775)
    return stain_at(
        image=image,
        x=0.35 + 0.3 * ((index * 53) % 100) / 100,
        y=0.15 + 0.6 * ((index * 37) % 100) / 100,
    )


def stain_at(*, image: Any, x: float, y: float, half_height: int = 11) -> Any:
    """*image* with a coffee stain over about one and a half printed lines
    (*half_height* pixels up and down), centred at the fractions *x* and
    *y* of its width and height."""
    from PIL import ImageDraw

    stained = image.convert("RGB")
    width, height = stained.size
    centre_x, centre_y = int(width * x), int(height * y)
    half_w, half_h = int(width * 0.3), half_height
    ImageDraw.Draw(stained, "RGBA").ellipse(
        [
            centre_x - half_w,
            centre_y - half_h,
            centre_x + half_w,
            centre_y + half_h,
        ],
        fill=(96, 62, 34, 242),
    )
    return stained


def seed_varied_history(
    *, root: Path, count: int, stain_every: int = STAIN_EVERY
) -> None:
    """Invented history for a demo of the local AI on realistic terms:
    four shops (see above), categories and ways of paying that mostly but
    not always follow the shop, and a stain on every *stain_every*-th
    photo.  Dated before the scenario's own receipt, oldest first."""
    from datetime import datetime, timedelta

    from gifs.automation.receipt_renderer import render, view_from_label

    template = template_label(root=root)
    first_day = datetime(2024, 10, 1, 9, 5)
    for index in range(count):
        shop, category, cash, with_subtotal = _VARIED_PATTERN[
            index % len(_VARIED_PATTERN)
        ]
        label = copy.deepcopy(template)
        moment = first_day + timedelta(
            days=(index * 97) // count, hours=index % 9, minutes=7 * index % 60
        )
        stamp = moment.strftime("%Y-%m-%dT%H:%M:00")
        if category == "repairs:bike":
            paid = round(14.5 + 6.35 * (index % 11), 2)
        elif category.startswith("food:"):
            paid = round(2.6 + 1.15 * (index % 7), 2)
        else:
            paid = round(11.35 + 3.17 * (index % 17), 2)
        name, street, house_nr, zipcode = shop
        label["receipt_category"] = category
        label["net_bought_items"]["description"] = category
        label["shop_identifier"]["name"] = name
        label["shop_identifier"]["address"].update(
            {"street": street, "house_nr": house_nr, "zipcode": zipcode}
        )
        transaction = label["net_bought_items"]["account_transactions"][0]
        if cash:
            note = 5.0 if paid <= 5 else 20.0 if paid <= 20 else 50.0
            note = 100.0 if paid > 50 else note
            transaction["account"].update(
                {"bank": "wallet", "account_type": "physical"}
            )
            transaction["tendered_amount_out"] = note
            transaction["change_returned"] = round(note - paid, 2)
        else:
            transaction["tendered_amount_out"] = paid
            transaction["change_returned"] = 0.0
        label["total_tax"] = round(paid * 0.21 / 1.21, 2)
        # The subtotal is optional: it was filled in for some receipts and
        # left empty for most, as people do.
        label["subtotal"] = (
            round(paid - label["total_tax"], 2) if with_subtotal else None
        )
        for holder in (label, label["net_bought_items"], transaction):
            holder["the_date"] = stamp
        stem = f"history_{index:02d}"
        raw = root / "receipt_images_input" / f"{stem}.jpg"
        image, _ = render(view=view_from_label(label=label))
        if stain_every and index % stain_every == stain_every - 1:
            image = _stain(image=image, index=index, on_payment=cash)
        image.convert("RGB").save(raw, "JPEG")
        image.convert("RGB").save(
            root / "receipt_images_processed" / f"{stem}_cropped.jpg", "JPEG"
        )
        label["raw_img_filepaths"] = [str(raw)]
        label.pop("raw_img_filepath", None)
        folder = root / "receipt_labels" / stem
        folder.mkdir(parents=True)
        (folder / LABEL_FILENAME).write_text(json.dumps(label, indent=4))
