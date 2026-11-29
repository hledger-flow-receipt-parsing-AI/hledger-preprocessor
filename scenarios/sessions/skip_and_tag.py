"""The skip-and-tag session: its second receipt photo, and its facts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

SECOND_STEM = "zz_coffee_cash"  # sorts after the scenario's own photo


def setup(ctx: Any) -> None:
    """A second receipt photo (the coffee receipt of the cash story,
    drawn by the same renderer), and every photo counted as rotated and
    cropped already: the labeller goes straight to its questions."""
    from gifs.automation.receipt_editor import (
        _precreate_rotation_and_crop_metadata,
    )
    from gifs.automation.receipt_renderer import render, view_from_manifest
    from scenarios.harness.manifest import load_manifest

    image, _boxes = render(
        view=view_from_manifest(manifest=load_manifest("US-2b.2"))
    )
    image.convert("RGB").save(
        ctx.root / "receipt_images_input" / f"{SECOND_STEM}.jpg", "JPEG"
    )
    image.convert("RGB").save(
        ctx.root / "receipt_images_processed" / f"{SECOND_STEM}_cropped.jpg",
        "JPEG",
    )
    _precreate_rotation_and_crop_metadata(
        yaml.safe_load(ctx.config.read_text())
    )


def collect(ctx: Any) -> dict[str, Any]:
    labels = [
        json.loads(path.read_text())
        for path in sorted(
            (ctx.root / "receipt_labels").glob(
                "*/receipt_image_to_obj_label.json"
            )
        )
    ]
    photos = sorted(
        path.name for path in (ctx.root / "receipt_images_input").iterdir()
    )
    facts: dict[str, Any] = {"labels": len(labels), "photos": len(photos)}
    facts["skipped_photo_has_label"] = any(
        Path(str(photo)).stem == SECOND_STEM
        for label in labels
        for photo in label.get("raw_img_filepaths") or []
    )
    if labels:
        label = labels[0]
        transaction = label["net_bought_items"]["account_transactions"][0]
        facts.update(
            {
                "label_tags": label.get("tags") or [],
                "label_tags_text": ", ".join(label.get("tags") or []),
                "label_shop": label["shop_identifier"]["name"],
                "label_amount": f"{transaction['tendered_amount_out']:g}",
            }
        )
    return facts
