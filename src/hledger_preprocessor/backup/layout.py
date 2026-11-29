"""Which folders of a finance root are what, read from its config.yaml.

The config is read as plain YAML, not as a ``Config``: a backup must also
work on a root that the rest of the program refuses (a missing folder, a
category the rules do not know).
"""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import yaml
from typeguard import typechecked

from hledger_preprocessor.backup.errors import BackupError

# Photos: never inside a snapshot, always listed in it with their SHA-256.
IMAGE_EXTENSIONS = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".heic",
        ".heif",
        ".webp",
        ".tif",
        ".tiff",
        ".bmp",
        ".gif",
    }
)

DEFAULT_MAX_FILE_MB = 20

ORIGINAL = "original"
ROTATED = "rotated"
CROPPED = "cropped"
OTHER = "other"
KINDS = (ORIGINAL, ROTATED, CROPPED, OTHER)


@dataclass(frozen=True)
class BackupSettings:
    """The ``backup:`` section of config.yaml (all of it optional)."""

    repo: str | None = None
    user: str | None = None


@dataclass(frozen=True)
class RootLayout:
    """A finance root and the names of the folders the backup treats
    specially.  Folder names are relative to ``root``, with ``/``."""

    root: str
    config_path: str
    input_dir: str = "receipt_images_input"
    processed_dir: str = "receipt_images_processed"
    labels_dir: str = "receipt_labels"
    rotate_suffix: str = "_rotated"
    crop_suffix: str = "_cropped"
    # Made again by the pipeline: left out.
    generated: tuple[str, ...] = ()
    # The user's own patterns (config.yaml, backup: exclude:).
    exclude: tuple[str, ...] = ()
    max_file_bytes: int = DEFAULT_MAX_FILE_MB * 1024 * 1024

    @typechecked
    def is_image(self, *, rel: str) -> bool:
        return PurePosixPath(rel).suffix.lower() in IMAGE_EXTENSIONS

    @typechecked
    def image_kind(self, *, rel: str) -> str:
        """original (as photographed), rotated, cropped, or other."""
        path = PurePosixPath(rel)
        if _is_inside(rel=rel, folder=self.input_dir):
            return ORIGINAL
        if _is_inside(rel=rel, folder=self.processed_dir):
            if path.stem.endswith(self.rotate_suffix):
                return ROTATED
            if path.stem.endswith(self.crop_suffix):
                return CROPPED
        return OTHER

    @typechecked
    def why_left_out(self, *, rel: str) -> str | None:
        """The reason a file or folder is not in the backup, or None."""
        if PurePosixPath(rel).name == ".git":
            return "a git repository"
        for folder in self.generated:
            if rel == folder:
                return "made again by the pipeline"
        for pattern in self.exclude:
            if rel == pattern or fnmatch.fnmatchcase(rel, pattern):
                return f"excluded in config.yaml ({pattern})"
        return None


@typechecked
def _is_inside(*, rel: str, folder: str) -> bool:
    return bool(folder) and rel.startswith(folder.rstrip("/") + "/")


@typechecked
def _relative_folder(*, value: Any) -> str | None:
    """A folder name of the config as a clean relative path, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = os.path.normpath(value.strip()).replace(os.sep, "/")
    if cleaned.startswith("/") or cleaned.startswith("..") or cleaned == ".":
        return None
    return cleaned


@typechecked
def read_config_dict(*, config_path: str) -> dict[str, Any]:
    if not os.path.isfile(config_path):
        raise BackupError(f"There is no config file at {config_path}")
    with open(config_path, encoding="utf-8") as file:
        loaded = yaml.safe_load(file)
    if not isinstance(loaded, dict):
        raise BackupError(f"{config_path} is not a config (no keys in it).")
    return loaded


@typechecked
def load_layout(*, config_path: str) -> tuple[RootLayout, BackupSettings]:
    """The layout of the finance root this config is of, and its
    ``backup:`` settings."""
    config_path = os.path.abspath(os.path.expanduser(config_path))
    config = read_config_dict(config_path=config_path)
    dir_paths = config.get("dir_paths") or {}
    root_value = dir_paths.get("root_finance_path")
    if not isinstance(root_value, str) or not root_value.strip():
        raise BackupError(
            f"{config_path} names no finance root"
            " (dir_paths: root_finance_path:)."
        )
    root = os.path.abspath(os.path.expanduser(root_value.strip()))
    if not os.path.isdir(root):
        raise BackupError(f"The finance root {root} does not exist.")

    receipt_img = (config.get("file_names") or {}).get("receipt_img") or {}
    backup = config.get("backup") or {}
    if not isinstance(backup, dict):
        raise BackupError("backup: in config.yaml must hold keys.")

    generated = tuple(
        folder
        for folder in (
            _relative_folder(value=dir_paths.get("working_subdir")),
            _relative_folder(value=dir_paths.get("hledger_plot_dir")),
        )
        if folder is not None
    )
    exclude_value = backup.get("exclude") or []
    if isinstance(exclude_value, str):
        exclude_value = [exclude_value]
    exclude = tuple(str(pattern).strip("/") for pattern in exclude_value)
    max_file_mb = backup.get("max_file_mb", DEFAULT_MAX_FILE_MB)
    if not isinstance(max_file_mb, (int, float)) or max_file_mb <= 0:
        raise BackupError("backup: max_file_mb: must be a positive number.")

    defaults = RootLayout(root=root, config_path=config_path)
    layout = RootLayout(
        root=root,
        config_path=config_path,
        input_dir=_relative_folder(
            value=dir_paths.get("receipt_images_input_dir")
        )
        or defaults.input_dir,
        processed_dir=_relative_folder(
            value=dir_paths.get("receipt_images_processed_dir")
        )
        or defaults.processed_dir,
        labels_dir=_relative_folder(value=dir_paths.get("receipt_labels_dir"))
        or defaults.labels_dir,
        rotate_suffix=str(receipt_img.get("rotate") or defaults.rotate_suffix),
        crop_suffix=str(receipt_img.get("crop") or defaults.crop_suffix),
        generated=generated,
        exclude=exclude,
        max_file_bytes=int(max_file_mb * 1024 * 1024),
    )
    repo = backup.get("repo")
    user = backup.get("user")
    settings = BackupSettings(
        repo=os.path.expanduser(str(repo)) if repo else None,
        user=str(user) if user else None,
    )
    return layout, settings
