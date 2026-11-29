"""Which receipt photos can be worked on right after a restore.

A restored finance root has placeholders where the photos were.  For a
receipt that has its label that does not matter: nobody needs to look at
it again.  A receipt without a label cannot be rotated, cropped, grouped
or labelled from a placeholder, so it waits until ``--relink-images`` has
put its photo back.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Collection

from hledger_core.image_placeholder import is_placeholder
from typeguard import typechecked


@typechecked
def photos_waiting_for_relink(
    *,
    raw_paths: list[str],
    placeholders: Collection[str],
    labelled: Collection[str],
    groups: list[list[str]] | None = None,
) -> set[str]:
    """The photos of ``raw_paths`` that cannot be worked on now.

    ``placeholders`` holds the photos that are a placeholder (or whose
    rotated or cropped version is one), ``labelled`` the photos a label
    names, ``groups`` the saved grouping (several photos of one receipt).
    A receipt waits as a whole: one placeholder among its photos is
    enough, and one labelled photo makes all of them labelled.
    """
    if not placeholders:
        return set()
    group_of: dict[str, list[str]] = {}
    for group in groups or []:
        for path in group:
            group_of.setdefault(path, group)
    present = set(raw_paths)
    waiting: set[str] = set()
    for path in raw_paths:
        receipt = group_of.get(path, [path])
        if any(member in labelled for member in receipt):
            continue
        if any(member in placeholders for member in receipt):
            waiting.update(member for member in receipt if member in present)
    return waiting


@typechecked
def _has_a_placeholder(*, config: Any, raw_path: str) -> bool:
    """Whether the photo, its rotated or its cropped version is a
    placeholder."""
    if is_placeholder(path=raw_path):
        return True
    names = config.file_names.receipt_img
    processed_dir = config.dir_paths.get_path(
        "receipt_images_processed_dir", absolute=True
    )
    stem = Path(raw_path).stem
    return any(
        is_placeholder(path=os.path.join(processed_dir, name))
        for name in (
            f"{stem}{names.rotate}{names.rotate_ext}",
            f"{stem}{names.crop}{names.crop_ext}",
        )
    )


@typechecked
def without_waiting_photos(
    *, config: Any, raw_paths: list[str]
) -> tuple[list[str], set[str]]:
    """``raw_paths`` without the photos that wait for ``--relink-images``,
    and those photos.  Says so on the terminal when there are any."""
    placeholders = {
        path
        for path in raw_paths
        if _has_a_placeholder(config=config, raw_path=path)
    }
    if not placeholders:
        return raw_paths, set()

    from hledger_receipt_processing.receipts_to_objects.group_images import (
        build_labelled_raw_paths,
        load_image_grouping,
    )

    waiting = photos_waiting_for_relink(
        raw_paths=raw_paths,
        placeholders=placeholders,
        labelled=set(build_labelled_raw_paths(config=config)),
        groups=load_image_grouping(config=config),
    )
    if waiting:
        print(
            f"{len(waiting)} receipt photo(s) without a label are"
            " placeholders of a restored backup (the photo itself, or its"
            " rotated or cropped version). They are left out until the"
            " photos are back: hledger_preprocessor --config <config.yaml>"
            " --relink-images <folder with photos>"
        )
    return [path for path in raw_paths if path not in waiting], waiting


@typechecked
def warn_before_training(*, config_path: str) -> int:
    """Say so when photos are still placeholders: a model trained now has
    not seen them (hledger-ai leaves placeholders out).  Returns how many
    photos are placeholders."""
    from hledger_preprocessor.backup.layout import load_layout
    from hledger_preprocessor.backup.relink import count_placeholders

    layout, _settings = load_layout(config_path=config_path)
    waiting = sum(count_placeholders(layout=layout).values())
    if waiting:
        print(
            f"Note: {waiting} receipt photo(s) are placeholders of a"
            " restored backup. Models trained now learn nothing from those"
            " receipts' photos: put the photos back first (--relink-images"
            " <folder with photos>), then train."
        )
    return waiting
