"""Test data seeders for populating test environments with realistic data."""

from __future__ import annotations

from pathlib import Path
from pprint import pprint
from typing import TYPE_CHECKING, Any

from typeguard import typechecked

from hledger_preprocessor.config.Config import Config
from hledger_preprocessor.dir_reading_and_writing import get_receipt_folder_name

if TYPE_CHECKING:
    from PIL.Image import Image


def _create_receipt_image(data: dict[str, Any], receipt_index: int) -> Image:
    """Render a receipt image from label JSON data.

    Delegates to ``gifs.automation.receipt_renderer`` — the same renderer that
    produces the site's receipt images and highlight boxes — so the picture
    the TUI labels in tests is the picture the demo pages show.
    ``receipt_index`` is kept for the old call sites; the rendering is
    deterministic (vendored font) and no longer varies per index.
    """
    import sys

    repo_root = Path(__file__).resolve().parent.parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from gifs.automation.receipt_renderer import render, view_from_label

    del receipt_index
    img, _boxes = render(view=view_from_label(label=data))
    return img


@typechecked
def _seed_receipt_images(
    *, config: Config, source_json_paths: list[Path]
) -> None:
    """Seed receipt images (input + cropped) into a test environment.

    Creates realistic receipt images from JSON data and places them
    in the input and processed directories. Does NOT create label JSON files.

    Args:
        config: The Config object containing directory paths.
        source_json_paths: List of paths to JSON files containing receipt data.
    """
    import json

    imgs_dir = Path(
        config.dir_paths.get_path("receipt_images_input_dir", absolute=True)
    )
    processed_dir = Path(
        config.dir_paths.get_path("receipt_images_processed_dir", absolute=True)
    )

    for i, src_path in enumerate(source_json_paths):
        if not src_path.exists():
            continue

        data = json.loads(src_path.read_text())
        # Support both old and new JSON key names.
        _old_path = (
            data.get("raw_img_filepath")
            or data.get("raw_img_filepaths", [""])[0]
        )
        img_filename = Path(_old_path).name
        new_img_path = imgs_dir / img_filename

        # Create a realistic receipt image from the JSON data
        img = _create_receipt_image(data, i)
        img.save(new_img_path, "JPEG")

        # Also create the cropped/processed version of the image
        img_stem = Path(img_filename).stem
        cropped_filename = f"{img_stem}_cropped.jpg"
        cropped_path = processed_dir / cropped_filename
        img_cropped = _create_receipt_image(data, i + 100)
        img_cropped.save(cropped_path, "JPEG")

        print(f"seeded receipt image: {new_img_path}")
        print(f"seeded cropped image: {cropped_path}")


@typechecked
def seed_receipts_into_root(
    *, config: Config, source_json_paths: list[Path]
) -> None:
    """Seed receipt data into a test environment.

    Creates realistic receipt images from JSON data and places them
    in the appropriate directories according to the config.
    Also creates label JSON files in receipt_labels/.

    Args:
        config: The Config object containing directory paths.
        source_json_paths: List of paths to JSON files containing receipt data.
    """
    import json

    labels_dir = Path(
        config.dir_paths.get_path("receipt_labels_dir", absolute=True)
    )
    imgs_dir = Path(
        config.dir_paths.get_path("receipt_images_input_dir", absolute=True)
    )
    processed_dir = Path(
        config.dir_paths.get_path("receipt_images_processed_dir", absolute=True)
    )

    for i, src_path in enumerate(source_json_paths):
        if not src_path.exists():
            continue

        # Load and update the JSON to point to the new temp root
        data = json.loads(src_path.read_text())
        # Support both old and new JSON key names.
        _old_path = (
            data.get("raw_img_filepath")
            or data.get("raw_img_filepaths", [""])[0]
        )
        img_filename = Path(_old_path).name
        new_img_path = imgs_dir / img_filename

        # Create a realistic receipt image from the JSON data
        img = _create_receipt_image(data, i)
        img.save(new_img_path, "JPEG")
        # Write new-format key; old labels normalized on load.
        data.pop("raw_img_filepath", None)
        data["raw_img_filepaths"] = [str(new_img_path)]

        # Also create the cropped/processed version of the image
        # The cropped filename is: {basename}_cropped.jpg
        img_stem = Path(img_filename).stem
        cropped_filename = f"{img_stem}_cropped.jpg"
        cropped_path = processed_dir / cropped_filename
        # Use same image for cropped version (slightly different to get unique hash)  # noqa: E501
        img_cropped = _create_receipt_image(
            data, i + 100
        )  # Different index for unique hash
        img_cropped.save(cropped_path, "JPEG")

        # Use the hash-based folder name that the code expects
        # This matches how get_label_filepath() computes the path
        receipt_folder_name = get_receipt_folder_name(
            cropped_receipt_img_filepath=str(cropped_path)
        )
        receipt_subdir = labels_dir / receipt_folder_name
        receipt_subdir.mkdir(parents=True, exist_ok=True)
        # Save as receipt_image_to_obj_label.json - the filename expected by hledger_preprocessor  # noqa: E501
        dest_path = receipt_subdir / "receipt_image_to_obj_label.json"
        dest_path.write_text(json.dumps(data))
        print("wrote:")
        pprint(data)
        print("to:")
        print(dest_path)


@typechecked
def seed_receipt_images_only(
    *, config: Config, source_json_paths: list[Path]
) -> None:
    """Seed only receipt images (no labels) into a test environment.

    Creates realistic receipt images in receipt_images_input/ and
    receipt_images_processed/ but does NOT create label JSON files
    in receipt_labels/. This simulates having unlabelled receipts
    that --tui-label-receipts can pick up.

    Args:
        config: The Config object containing directory paths.
        source_json_paths: List of paths to JSON files containing receipt data.
    """
    _seed_receipt_images(config=config, source_json_paths=source_json_paths)
