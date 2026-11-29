"""Put the photos back in a restored finance root.

A restore leaves a placeholder where every photo was; each placeholder
names its photo's SHA-256 and size.  ``relink`` goes through folders of
photos (a phone dump, an old disk; names and folders do not matter),
and copies every file whose bytes are a wanted photo to the place, and
under the name, the labels know it by.  Originals, rotated and cropped
photos are found the same way.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from dataclasses import dataclass, field

from hledger_core.image_placeholder import read_placeholder
from typeguard import typechecked

from hledger_preprocessor.backup.errors import BackupError
from hledger_preprocessor.backup.layout import KINDS, RootLayout

_CHUNK = 1024 * 1024


@dataclass
class RelinkReport:
    # Per kind (original, rotated, cropped, other).
    restored: dict[str, int] = field(
        default_factory=lambda: {kind: 0 for kind in KINDS}
    )
    still_missing: dict[str, int] = field(
        default_factory=lambda: {kind: 0 for kind in KINDS}
    )
    files_looked_at: int = 0
    files_hashed: int = 0

    @property
    def total_restored(self) -> int:
        return sum(self.restored.values())

    @property
    def total_missing(self) -> int:
        return sum(self.still_missing.values())


@typechecked
def find_placeholders(
    *, layout: RootLayout
) -> dict[tuple[str, int], list[str]]:
    """The placeholders in the finance root: (sha256, size) of the photo
    each stands for → where it stands (relative paths)."""
    wanted: dict[tuple[str, int], list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(layout.root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, layout.root).replace(os.sep, "/")
            if not layout.is_image(rel=rel) or os.path.islink(path):
                continue
            stand_in = read_placeholder(path=path)
            if stand_in is not None:
                wanted.setdefault((stand_in.sha256, stand_in.size), []).append(
                    rel
                )
    return wanted


@typechecked
def _sha256(*, path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as file:
        while True:
            chunk = file.read(_CHUNK)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


@typechecked
def _put_back(*, source: str, destination: str, sha256: str) -> None:
    """Copy ``source`` over the placeholder at ``destination``; the copy
    is checked before it takes the placeholder's place."""
    folder = os.path.dirname(destination)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".relinking-")
    os.close(handle)
    try:
        shutil.copyfile(source, temporary)
        if _sha256(path=temporary) != sha256:
            raise BackupError(
                f"{source} changed while it was being copied; run again."
            )
        shutil.copystat(source, temporary)
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


@typechecked
def relink(*, layout: RootLayout, sources: list[str]) -> RelinkReport:
    """Replace placeholders in the finance root by the photos found in
    ``sources`` (folders, searched through all their subfolders, or
    single files).  Nothing in ``sources`` is changed or removed."""
    for source in sources:
        if not os.path.exists(source):
            raise BackupError(f"There is no folder or file {source}")
    report = RelinkReport()
    wanted = find_placeholders(layout=layout)
    # Only a file of a wanted size can be a wanted photo: everything else
    # (other photos, videos) is passed over without reading it.
    wanted_sizes: set[int] = {size for _sha256_hex, size in wanted}

    for path in _files_in(sources=sources):
        if not wanted:
            break
        report.files_looked_at += 1
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size not in wanted_sizes or read_placeholder(path=path) is not None:
            continue
        try:
            digest = _sha256(path=path)
        except OSError:
            continue
        report.files_hashed += 1
        places = wanted.pop((digest, size), None)
        if places is None:
            continue
        for rel in places:
            _put_back(
                source=path,
                destination=os.path.join(layout.root, rel),
                sha256=digest,
            )
            report.restored[layout.image_kind(rel=rel)] += 1

    for places in wanted.values():
        for rel in places:
            report.still_missing[layout.image_kind(rel=rel)] += 1
    return report


@typechecked
def _files_in(*, sources: list[str]) -> list[str]:
    found: list[str] = []
    for source in sources:
        source = os.path.abspath(os.path.expanduser(source))
        if os.path.isfile(source):
            found.append(source)
            continue
        for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
            dirnames.sort()
            for name in sorted(filenames):
                path = os.path.join(dirpath, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    found.append(path)
    return found


@typechecked
def count_placeholders(*, layout: RootLayout) -> dict[str, int]:
    """How many photos per kind are still placeholders."""
    counts = {kind: 0 for kind in KINDS}
    for places in find_placeholders(layout=layout).values():
        for rel in places:
            counts[layout.image_kind(rel=rel)] += 1
    return counts
