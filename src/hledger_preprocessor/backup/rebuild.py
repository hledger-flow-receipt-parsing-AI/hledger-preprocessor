"""Make the rotated and cropped photos again from the originals.

A phone holds only the photos as they were taken.  The rotated and
cropped versions the labeller made of them are not there, but how they
were made is in the backup: ``<processed>/<photo>.json`` holds the angle
and the crop corners.  Doing the same again to the original gives the
same picture, and with the same Pillow the same bytes; the placeholder
knows the SHA-256 of the file of then, so the result says which it is.

The two operations below repeat what hledger-receipt-processing does when
the user presses Enter in the rotate and the crop window
(``rotate_and_save_image``, ``crop_and_save_image``).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from typing import Any

from hledger_core.image_placeholder import is_placeholder, read_placeholder
from typeguard import typechecked

from hledger_preprocessor.backup.layout import CROPPED, ROTATED, RootLayout
from hledger_preprocessor.backup.snapshot import sha256_of_file

GROUPING_FILENAME = "image_grouping.json"


@dataclass
class RebuildReport:
    # Same bytes as the file of then, per kind (rotated, cropped).
    identical: dict[str, int] = field(
        default_factory=lambda: {ROTATED: 0, CROPPED: 0}
    )
    # The same picture made again, but other bytes (another Pillow).
    remade: dict[str, int] = field(
        default_factory=lambda: {ROTATED: 0, CROPPED: 0}
    )
    failed: int = 0

    @property
    def total(self) -> int:
        return sum(self.identical.values()) + sum(self.remade.values())


@typechecked
def _operation(*, metadata: dict[str, Any], kind: str) -> dict[str, Any] | None:
    operations = metadata.get("operations")
    if not isinstance(operations, list):
        return None
    for operation in operations:
        if (
            isinstance(operation, dict)
            and operation.get("type") == kind
            and operation.get("applied")
        ):
            return operation
    return None


@typechecked
def _name_in_metadata(
    *, metadata: dict[str, Any], key: str, default: str
) -> str:
    """The file name the metadata gives under ``key`` (its folder is the
    one of the restored root, whatever folder the metadata names)."""
    value = metadata.get(key)
    if isinstance(value, str) and value:
        return os.path.basename(value)
    return default


@typechecked
def _save_in_place_of(
    *, image: Any, placeholder: str, report: RebuildReport, kind: str
) -> None:
    """Save ``image`` where the placeholder is, as the labeller saves it
    (Pillow picks the format from the file name)."""
    expected = read_placeholder(path=placeholder)
    extension = os.path.splitext(placeholder)[1]
    handle, temporary = tempfile.mkstemp(
        dir=os.path.dirname(placeholder),
        prefix=".rebuilding-",
        suffix=extension,
    )
    os.close(handle)
    try:
        if image.mode == "RGBA":
            image = image.convert("RGB")
        image.save(temporary)
        same = (
            expected is not None
            and sha256_of_file(path=temporary) == expected.sha256
        )
        os.chmod(temporary, 0o644)
        os.replace(temporary, placeholder)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
    (report.identical if same else report.remade)[kind] += 1


@typechecked
def _rebuild_one(
    *,
    layout: RootLayout,
    stem: str,
    metadata: dict[str, Any],
    report: RebuildReport,
) -> None:
    from PIL import Image

    input_dir = os.path.join(layout.root, layout.input_dir)
    processed_dir = os.path.join(layout.root, layout.processed_dir)
    original = os.path.join(
        input_dir,
        _name_in_metadata(
            metadata=metadata, key="original_path", default=f"{stem}.jpg"
        ),
    )
    rotated = os.path.join(
        processed_dir,
        _name_in_metadata(
            metadata=metadata,
            key="rotated_path",
            default=f"{stem}{layout.rotate_suffix}.jpg",
        ),
    )
    cropped = os.path.join(
        processed_dir,
        _name_in_metadata(
            metadata=metadata,
            key="cropped_path",
            default=f"{stem}{layout.crop_suffix}.jpg",
        ),
    )

    rotate = _operation(metadata=metadata, kind="rotate")
    if (
        rotate is not None
        and is_placeholder(path=rotated)
        and os.path.isfile(original)
        and not is_placeholder(path=original)
    ):
        angle = int(rotate.get("angle_degrees") or 0)
        with Image.open(original) as picture:
            turned = picture.rotate(-angle, expand=True) if angle else picture
            _save_in_place_of(
                image=turned, placeholder=rotated, report=report, kind=ROTATED
            )

    crop = _operation(metadata=metadata, kind="crop")
    corners = crop.get("coordinates") if crop is not None else None
    if (
        isinstance(corners, dict)
        and is_placeholder(path=cropped)
        and os.path.isfile(rotated)
        and not is_placeholder(path=rotated)
    ):
        with Image.open(rotated) as picture:
            width, height = picture.size
            box = (
                int(corners["x1"] * width),
                int(corners["y1"] * height),
                int(corners["x2"] * width),
                int(corners["y2"] * height),
            )
            _save_in_place_of(
                image=picture.crop(box),
                placeholder=cropped,
                report=report,
                kind=CROPPED,
            )


@typechecked
def metadata_files(*, layout: RootLayout) -> list[str]:
    processed_dir = os.path.join(layout.root, layout.processed_dir)
    if not os.path.isdir(processed_dir):
        return []
    return sorted(
        os.path.join(processed_dir, name)
        for name in os.listdir(processed_dir)
        if name.endswith(".json") and name != GROUPING_FILENAME
    )


@typechecked
def rebuild_processed(*, layout: RootLayout) -> RebuildReport:
    """Replace the placeholders of rotated and cropped photos whose
    original is back by the photo made again.  A photo whose metadata is
    missing or unreadable keeps its placeholder."""
    report = RebuildReport()
    for path in metadata_files(layout=layout):
        stem = os.path.basename(path)[: -len(".json")]
        try:
            with open(path, encoding="utf-8") as file:
                metadata = json.load(file)
            if not isinstance(metadata, dict):
                continue
            _rebuild_one(
                layout=layout, stem=stem, metadata=metadata, report=report
            )
        except (OSError, ValueError, KeyError, TypeError):
            # A damaged photo or odd metadata: this one stays a
            # placeholder, the others go on.
            report.failed += 1
    return report
