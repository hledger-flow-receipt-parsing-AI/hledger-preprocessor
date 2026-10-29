"""The receipt image and its highlight boxes are a function of the manifest.

The same renderer seeds the image the TUI labels (materialize) and produces
the site's ``<stem>.png`` + ``<stem>_boxes.json``; the committed assets must
equal a fresh render so they cannot drift from the scenario.
"""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gifs.automation.receipt_renderer import (  # noqa: E402
    ASSETS_DIR,
    render,
    view_from_label,
    view_from_manifest,
)
from scenarios.harness.manifest import all_manifests  # noqa: E402

MANIFESTS = {m.id: m for m in all_manifests()}
REQUIRED_FIELDS = {"shop_name", "shop_street", "shop_city", "date"}
EXTRA_FIELDS = {
    "US-2b.3": {"withdrawal_amount", "exchange_rate", "atm_fee", "change"},
    "US-2b.4": {"amount", "amount_2", "bank_account_2"},
    "US-2b.5": {"amount", "change_2"},
}


@pytest.mark.parametrize("scenario_id", sorted(MANIFESTS))
def test_render_has_boxes_for_the_scenario_fields(scenario_id) -> None:
    image, boxes = render(
        view=view_from_manifest(manifest=MANIFESTS[scenario_id])
    )
    fields = set(boxes["fields"])
    assert REQUIRED_FIELDS <= fields, fields
    assert EXTRA_FIELDS.get(scenario_id, set()) <= fields, fields
    assert (boxes["image_width"], boxes["image_height"]) == image.size
    for name, rects in boxes["fields"].items():
        for rect in rects:
            assert 0 <= rect["x"] < image.width, (name, rect)
            assert 0 <= rect["y"] < image.height, (name, rect)
            assert rect["x"] + rect["w"] <= image.width + 2, (name, rect)
            assert rect["y"] + rect["h"] <= image.height + 2, (name, rect)


@pytest.mark.parametrize("scenario_id", sorted(MANIFESTS))
def test_committed_assets_equal_a_fresh_render(scenario_id) -> None:
    manifest = MANIFESTS[scenario_id]
    stem = manifest.fixtures["receipt_image_stem"]
    boxes_path = ASSETS_DIR / f"{stem}_boxes.json"
    png_path = ASSETS_DIR / f"{stem}.png"
    assert boxes_path.exists() and png_path.exists(), (
        "run `python -m gifs.automation.receipt_renderer --scenario"
        f" {scenario_id}`"
    )
    image, boxes = render(view=view_from_manifest(manifest=manifest))
    committed = json.loads(boxes_path.read_text())
    # Same fields and box counts exactly; coordinates within 2 px, so a
    # different FreeType build cannot turn CI red while real drift still does.
    assert set(committed["fields"]) == set(
        boxes["fields"]
    ), "fields drifted: re-render"
    for name, rects in boxes["fields"].items():
        old = committed["fields"][name]
        assert len(old) == len(rects), f"{name}: box count drifted: re-render"
        for a, b in zip(old, rects):
            for key in ("x", "y", "w", "h"):
                assert (
                    abs(a[key] - b[key]) <= 2
                ), f"{name}.{key} drifted: re-render"
    from PIL import Image

    with Image.open(png_path) as committed_png:
        assert abs(committed_png.size[0] - image.size[0]) <= 2
        assert abs(committed_png.size[1] - image.size[1]) <= 4


def test_label_view_renders_like_the_seeder() -> None:
    label = json.loads(
        (
            REPO_ROOT / "test/fixtures/receipts/groceries_ekoplaza_card.json"
        ).read_text()
    )
    image, boxes = render(view=view_from_label(label=label))
    assert image.width == 300
    assert {"shop_name", "amount", "total_tax"} <= set(boxes["fields"])
