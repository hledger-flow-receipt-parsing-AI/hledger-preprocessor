"""Render a scenario's receipt image AND the field boxes the site highlights.

One renderer for both consumers:

* the TUI run labels the image produced here (``materialize()`` seeds it as
  ``<stem>.jpg``), and
* the story page shows the same rendering as ``<stem>.png`` with
  ``<stem>_boxes.json`` describing where each field is drawn, keyed by the TUI
  question ids (``shop_name``, ``amount``, ``exchange_rate`` …) so a focus
  marker lights up exactly the text the user is typing.

The view model is built from the scenario manifest (``view_from_manifest``) or
from a label JSON (``view_from_label``, used by the test seeders), so the slip
always shows the facts of the scenario — a withdrawal slip shows the withdrawn
amount, the debited amount, the rate and the fees.  Fonts are vendored under
``gifs/assets/fonts`` so the rendering is identical on every machine.

    python -m gifs.automation.receipt_renderer --all          # refresh assets
    python -m gifs.automation.receipt_renderer --scenario US-2b.3
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FONT_DIR = REPO_ROOT / "gifs" / "assets" / "fonts"
ASSETS_DIR = REPO_ROOT / "gifs" / "assets" / "receipts"

WIDTH = 300
MARGIN = 17
LINE = 18
BACKGROUND = (255, 255, 253)
INK = "black"


@dataclass
class Line:
    """One printed line: left text, optional right-aligned value, box field."""

    left: str
    right: str = ""
    field: str | None = None  # question id whose box this line's VALUE is
    left_field: str | None = None  # question id for the LEFT text
    bold: bool = False
    centre: bool = False


@dataclass
class ReceiptView:
    shop_name: str
    street: str
    house_nr: str
    zipcode: str
    city: str
    country: str
    date: str  # YYYY-MM-DD
    time: str  # HH:MM
    items: list[Line] = field(default_factory=list)
    totals: list[Line] = field(default_factory=list)
    payments: list[Line] = field(default_factory=list)
    footer: tuple[str, str] = (
        "Thank you for shopping!",
        "Please keep this receipt",
    )


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    path = FONT_DIR / name
    if not path.exists():  # pragma: no cover - vendored font missing
        path = Path("/usr/share/fonts/truetype/dejavu") / name
    return ImageFont.truetype(str(path), size)


def _money(currency: str, amount: float) -> str:
    return f"{currency} {amount:.2f}"


def _pretty_category(category: str) -> str:
    return category.replace(":", " - ").title() if category else "Item"


# ---------------------------------------------------------------------------
# View models
# ---------------------------------------------------------------------------
def view_from_manifest(*, manifest) -> ReceiptView:
    """Receipt view for a scenario: card/cash, split, return or withdrawal."""
    from scenarios.harness.answers import account_blocks

    script = manifest.script
    shop = script.get("shop", {})
    view = ReceiptView(
        shop_name=str(shop.get("name", "SHOP")),
        street=str(shop.get("street", "")),
        house_nr=str(shop.get("house_nr", "")),
        zipcode=str(shop.get("zipcode", "")),
        city=str(shop.get("city", "")),
        country=str(shop.get("country", "")),
        date=str(script["date"]),
        time=str(script.get("time", "")),
    )
    withdrawal = script.get("withdrawal") or {}
    blocks = account_blocks(script=script)
    tax = float(script.get("total_tax") or 0)

    if withdrawal:
        currency = str(blocks[0]["currency"])
        withdrawn = float(blocks[0].get("change") or 0)
        debited = float(withdrawal["amount_debited"])
        view.items = [
            Line(
                "CASH WITHDRAWAL",
                _money(currency, withdrawn),
                field="change",
                left_field="is_withdrawal",
            ),
        ]
        view.totals = [
            Line(
                "DEBITED",
                _money(str(withdrawal["source_currency"]), debited),
                field="withdrawal_amount",
            ),
            # Printed the way the TUI asks for it: 1 source = X destination.
            Line(
                "RATE",
                f"1 {withdrawal['source_currency']} = "
                f"{float(withdrawal.get('exchange_rate') or 1):.4f} {currency}",
                field="exchange_rate",
            ),
            Line(
                "ATM FEE",
                _money(currency, float(withdrawal.get("atm_fee") or 0)),
                field="atm_fee",
            ),
            Line(
                "BANK FEE",
                _money(
                    str(withdrawal["source_currency"]),
                    float(withdrawal.get("bank_fee") or 0),
                ),
                field="bank_fee",
            ),
        ]
        source = withdrawal["source_account"]
        view.payments = [
            Line(
                "CARD",
                f"{source['bank']} {source['account_type']}",
                field="withdrawal_source",
            ),
            Line(
                "CURRENCY",
                str(withdrawal["source_currency"]),
                field="withdrawal_currency",
            ),
            Line(
                "TO WALLET",
                f"{blocks[0]['account']['bank']} "
                f"{blocks[0]['account']['account_type']}",
                field="bank_account",
            ),
            Line("DISPENSED", currency, field="currency"),
        ]
        return view

    purchases = [
        b
        for b in blocks
        if float(b.get("amount") or 0) >= float(b.get("change") or 0)
    ]
    returns = [
        b
        for b in blocks
        if float(b.get("amount") or 0) < float(b.get("change") or 0)
    ]
    currency = str(blocks[0]["currency"])
    paid = sum(
        float(b.get("amount") or 0) - float(b.get("change") or 0)
        for b in purchases
    )
    refunded = sum(
        float(b.get("change") or 0) - float(b.get("amount") or 0)
        for b in returns
    )
    total = paid - refunded
    view.items = [
        # The category question is about what was bought: the item text.
        Line(
            _pretty_category(str(script.get("category", ""))),
            _money(currency, paid),
            left_field="category",
        )
    ]
    if returns:
        view.items.append(
            Line("RETURNED", f"-{_money(currency, refunded)}", field="change_2")
        )
    view.totals = [
        Line("SUBTOTAL", _money(currency, total - tax), field="subtotal"),
        Line("TAX (BTW)", _money(currency, tax), field="total_tax"),
        Line("TOTAL", _money(currency, total), bold=True),
    ]
    for i, block in enumerate(blocks):
        suffix = "" if i == 0 else f"_{i + 1}"
        account = block["account"]
        is_card = account["account_type"] in ("checking", "savings")
        label = "CARD" if is_card else "CASH"
        amount = float(block.get("amount") or 0)
        change = float(block.get("change") or 0)
        if amount < change:  # a return
            view.payments.append(
                Line(
                    "REFUND TO CARD" if is_card else "REFUND",
                    _money(str(block["currency"]), change - amount),
                    field=f"change{suffix}",
                    left_field=f"bank_account{suffix}",
                )
            )
            continue
        view.payments.append(
            Line(
                label,
                _money(str(block["currency"]), amount),
                field=f"amount{suffix}",
                left_field=f"bank_account{suffix}",
            )
        )
        view.payments.append(
            Line(
                f"  {account['bank']} {account['account_type']}",
                str(block["currency"]),
                field=f"currency{suffix}",
                left_field=f"bank_account{suffix}",
            )
        )
        if change > 0:
            view.payments.append(
                Line(
                    "CHANGE",
                    _money(str(block["currency"]), change),
                    field=f"change{suffix}",
                )
            )
    return view


def view_from_label(*, label: dict[str, Any]) -> ReceiptView:
    """Receipt view for a label JSON (test seeders)."""
    shop = label.get("shop_identifier") or {}
    address = shop.get("address") or {}
    the_date = str(label.get("the_date", ""))
    bought = label.get("net_bought_items") or {}
    txns = bought.get("account_transactions") or []
    view = ReceiptView(
        shop_name=str(shop.get("name", "SHOP")),
        street=str(address.get("street", "")),
        house_nr=str(address.get("house_nr", "")),
        zipcode=str(address.get("zipcode", "")),
        city=str(address.get("city", "")),
        country=str(address.get("country", "")),
        date=the_date[:10],
        time=the_date[11:16] if len(the_date) > 15 else "",
    )
    currency = str(txns[0]["currency"]) if txns else "EUR"
    paid = sum(
        float(t["tendered_amount_out"]) - float(t["change_returned"])
        for t in txns
    )
    tax = float(label.get("total_tax") or 0)
    view.items = [
        Line(
            _pretty_category(
                str(
                    bought.get("description")
                    or label.get("receipt_category")
                    or ""
                )
            ),
            _money(currency, paid),
            field="category",
        )
    ]
    view.totals = [
        Line("SUBTOTAL", _money(currency, paid - tax), field="subtotal"),
        Line("TAX (BTW)", _money(currency, tax), field="total_tax"),
        Line("TOTAL", _money(currency, paid), bold=True),
    ]
    for i, txn in enumerate(txns):
        suffix = "" if i == 0 else f"_{i + 1}"
        is_card = txn["account"]["account_type"] in ("checking", "savings")
        view.payments.append(
            Line(
                "CARD" if is_card else "CASH",
                _money(str(txn["currency"]), float(txn["tendered_amount_out"])),
                field=f"amount{suffix}",
                left_field=f"bank_account{suffix}",
            )
        )
        if float(txn["change_returned"]) > 0:
            view.payments.append(
                Line(
                    "CHANGE",
                    _money(str(txn["currency"]), float(txn["change_returned"])),
                    field=f"change{suffix}",
                )
            )
    return view


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
class _Canvas:
    def __init__(self) -> None:
        self.font = _font(12)
        self.font_bold = _font(14, bold=True)
        self.boxes: dict[str, list[dict[str, int]]] = {}
        # Draw on a tall scratch image, crop to content at the end.
        self.img = Image.new("RGB", (WIDTH, 900), color=BACKGROUND)
        self.draw = ImageDraw.Draw(self.img)
        self.y = 15

    def _record(
        self, field_name: str | None, bbox: tuple[int, int, int, int]
    ) -> None:
        if not field_name:
            return
        x0, y0, x1, y1 = bbox
        self.boxes.setdefault(field_name, []).append(
            {"x": x0 - 2, "y": y0 - 2, "w": x1 - x0 + 4, "h": y1 - y0 + 4}
        )

    def text(
        self,
        x: int,
        text: str,
        *,
        anchor: str,
        bold: bool = False,
        field_name: str | None = None,
    ) -> None:
        font = self.font_bold if bold else self.font
        self.draw.text((x, self.y), text, fill=INK, font=font, anchor=anchor)
        self._record(
            field_name,
            self.draw.textbbox((x, self.y), text, font=font, anchor=anchor),
        )

    def centred(
        self,
        text: str,
        *,
        bold: bool = False,
        field_name: str | None = None,
        parts: list[tuple[str, str | None]] | None = None,
    ) -> None:
        """Centre a line; *parts* lets individual words carry their own box."""
        if parts:
            full = "".join(p for p, _ in parts)
            font = self.font_bold if bold else self.font
            x0 = WIDTH // 2 - int(self.draw.textlength(full, font=font) / 2)
            x = x0
            for part, part_field in parts:
                self.draw.text(
                    (x, self.y), part, fill=INK, font=font, anchor="la"
                )
                self._record(
                    part_field,
                    self.draw.textbbox(
                        (x, self.y), part, font=font, anchor="la"
                    ),
                )
                x += int(self.draw.textlength(part, font=font))
        else:
            self.text(
                WIDTH // 2, text, anchor="ma", bold=bold, field_name=field_name
            )
        self.y += LINE + (5 if bold else 0)

    def row(self, line: Line) -> None:
        self.text(
            MARGIN,
            line.left,
            anchor="la",
            bold=line.bold,
            field_name=line.left_field,
        )
        if line.right:
            self.text(
                WIDTH - MARGIN,
                line.right,
                anchor="ra",
                bold=line.bold,
                field_name=line.field,
            )
        self.y += LINE

    def rule(self, width: int = 1) -> None:
        self.y += 5
        self.draw.line(
            [(MARGIN, self.y), (WIDTH - MARGIN, self.y)], fill=INK, width=width
        )
        self.y += 10

    def finish(self) -> Image.Image:
        return self.img.crop((0, 0, WIDTH, self.y + 15))


def render(*, view: ReceiptView) -> tuple[Image.Image, dict[str, Any]]:
    """Draw *view*; return the image and its boxes JSON (dict)."""
    c = _Canvas()
    c.centred(view.shop_name.upper(), bold=True, field_name="shop_name")
    if view.street or view.house_nr:
        c.centred(
            "",
            parts=[
                (view.street, "shop_street"),
                (" ", None),
                (view.house_nr, "shop_house_nr"),
            ],
        )
    if view.zipcode or view.city:
        parts: list[tuple[str, str | None]] = [
            (view.zipcode, "shop_zipcode"),
            (" ", None),
            (view.city, "shop_city"),
        ]
        if view.country:
            parts += [(", ", None), (view.country, "shop_country")]
        c.centred("", parts=parts)
    c.rule()
    c.row(Line("Date:", "", left_field=None))
    # draw date/time as "Date: X" with the value boxed under `date`
    c.y -= LINE
    c.text(MARGIN, f"Date: {view.date}", anchor="la", field_name="date")
    c.y += LINE
    if view.time:
        c.text(MARGIN, f"Time: {view.time}", anchor="la", field_name="date")
        c.y += LINE
    c.rule()
    c.text(MARGIN, "ITEMS", anchor="la", bold=True)
    c.y += LINE + 3
    for line in view.items:
        c.row(line)
    c.rule()
    for line in view.totals:
        if line.bold:
            c.rule(width=2)
        c.row(line)
    c.rule()
    for line in view.payments:
        c.row(line)
    c.rule()
    c.y += 5
    c.centred(view.footer[0])
    c.centred(view.footer[1])
    img = c.finish()
    boxes = {
        "image_width": img.width,
        "image_height": img.height,
        "fields": {k: v for k, v in sorted(c.boxes.items())},
    }
    return img, boxes


def write_assets(*, manifest, out_dir: Path = ASSETS_DIR) -> tuple[Path, Path]:
    """Write ``<stem>.png`` + ``<stem>_boxes.json`` for a manifest."""
    stem = manifest.fixtures.get("receipt_image_stem") or manifest.slug
    img, boxes = render(view=view_from_manifest(manifest=manifest))
    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / f"{stem}.png"
    img.save(png, "PNG")
    boxes_path = out_dir / f"{stem}_boxes.json"
    boxes_path.write_text(json.dumps(boxes, indent=2, sort_keys=True) + "\n")
    return png, boxes_path


def main(argv: list[str] | None = None) -> int:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from scenarios.harness import all_manifests, load_manifest

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", help="one scenario id")
    parser.add_argument("--all", action="store_true", help="every manifest")
    parser.add_argument("--out", type=Path, default=ASSETS_DIR)
    args = parser.parse_args(argv)
    manifests = all_manifests() if args.all else [load_manifest(args.scenario)]
    if not manifests:
        parser.error("give --scenario <id> or --all")
    for manifest in manifests:
        png, boxes = write_assets(manifest=manifest, out_dir=args.out)
        print(f"  {manifest.id}: {png.name}, {boxes.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
