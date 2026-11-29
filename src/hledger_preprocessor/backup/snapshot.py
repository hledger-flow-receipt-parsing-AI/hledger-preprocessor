"""A snapshot of a finance root: what goes in, the tar.gz it becomes, and
putting it back.

Inside the (encrypted) tar.gz:

    manifest.json     what the snapshot is of and holds, see ``build_manifest``
    root/<path>       every file of the finance root that is in the backup

Photos are not in it.  The manifest lists each one with its size and
SHA-256, and ``restore`` writes a placeholder (``hledger_core
.image_placeholder``) where it was.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from hledger_core.image_placeholder import make_placeholder, read_placeholder
from typeguard import typechecked

from hledger_preprocessor.backup.errors import BackupError
from hledger_preprocessor.backup.layout import KINDS, RootLayout

FORMAT = "hledger-finance-backup"
FORMAT_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATA_PREFIX = "root/"

# Files in which a restore into another folder rewrites the old root path
# (labels, photo metadata and the grouping hold absolute photo paths).
REBASED_EXTENSIONS = (".json", ".yaml", ".yml")

_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class FileEntry:
    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class ImageEntry:
    path: str
    size: int
    sha256: str
    kind: str


@dataclass(frozen=True)
class LeftOut:
    path: str
    reason: str


@dataclass
class Collected:
    """What a walk over the finance root found."""

    files: list[FileEntry] = field(default_factory=list)
    images: list[ImageEntry] = field(default_factory=list)
    dirs: list[str] = field(default_factory=list)
    left_out: list[LeftOut] = field(default_factory=list)
    # Where each file of ``files`` is on disk.
    sources: dict[str, str] = field(default_factory=dict)
    # Its bytes, read once (see ``_take``), and its (mtime, mode).
    contents: dict[str, bytes] = field(default_factory=dict)
    modes: dict[str, tuple[int, int]] = field(default_factory=dict)
    # The config file's path inside the snapshot.
    config: str = "config.yaml"


@dataclass
class RestoreReport:
    target: str
    old_root: str
    files: int = 0
    placeholders: dict[str, int] = field(default_factory=dict)
    rebased_files: int = 0
    config_path: str | None = None
    config_root_ok: bool = True


@typechecked
def sha256_of_file(*, path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as file:
        while True:
            chunk = file.read(_CHUNK)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


@typechecked
def _join(*, folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


@typechecked
def collect(*, layout: RootLayout) -> Collected:
    """Walk the finance root: the files that go in, the photos that are
    listed, and what is left out and why."""
    found = Collected()
    root = layout.root
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir

        kept: list[str] = []
        for name in sorted(dirnames):
            rel = _join(folder=rel_dir, name=name)
            if os.path.islink(os.path.join(dirpath, name)):
                found.left_out.append(LeftOut(rel, "a symbolic link"))
                continue
            reason = layout.why_left_out(rel=rel)
            if reason is not None:
                found.left_out.append(LeftOut(rel + "/", reason))
                continue
            kept.append(name)
            found.dirs.append(rel)
        dirnames[:] = kept

        for name in sorted(filenames):
            rel = _join(folder=rel_dir, name=name)
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                found.left_out.append(LeftOut(rel, "a symbolic link"))
                continue
            if not os.path.isfile(path):
                found.left_out.append(LeftOut(rel, "not a regular file"))
                continue
            reason = layout.why_left_out(rel=rel)
            if reason is not None:
                found.left_out.append(LeftOut(rel, reason))
                continue
            if layout.is_image(rel=rel):
                found.images.append(_image_entry(layout=layout, rel=rel))
                continue
            size = os.path.getsize(path)
            if size > layout.max_file_bytes:
                megabytes = layout.max_file_bytes // (1024 * 1024)
                found.left_out.append(
                    LeftOut(rel, f"larger than {megabytes} MB")
                )
                continue
            _take(found=found, rel=rel, path=path)

    _add_config(layout=layout, found=found)
    return found


@typechecked
def _take(*, found: Collected, rel: str, path: str) -> None:
    """Read a file, once: the bytes that are hashed are the bytes that go
    into the snapshot, also when a program that is still open (a TUI that
    saves at every key) writes the file again a moment later."""
    with open(path, "rb") as file:
        data = file.read()
    status = os.stat(path)
    found.files.append(
        FileEntry(
            path=rel, size=len(data), sha256=hashlib.sha256(data).hexdigest()
        )
    )
    found.sources[rel] = path
    found.contents[rel] = data
    found.modes[rel] = (int(status.st_mtime), (status.st_mode & 0o777) | 0o600)


@typechecked
def _image_entry(*, layout: RootLayout, rel: str) -> ImageEntry:
    """A photo's entry.  A placeholder of an earlier restore is listed as
    the photo it stands for, so a photo that is not back yet is not lost
    from the next backup."""
    path = os.path.join(layout.root, rel)
    stand_in = read_placeholder(path=path)
    kind = layout.image_kind(rel=rel)
    if stand_in is not None:
        return ImageEntry(
            path=rel, size=stand_in.size, sha256=stand_in.sha256, kind=kind
        )
    return ImageEntry(
        path=rel,
        size=os.path.getsize(path),
        sha256=sha256_of_file(path=path),
        kind=kind,
    )


@typechecked
def _add_config(*, layout: RootLayout, found: Collected) -> None:
    """The config is always in the snapshot, also when it is kept outside
    the finance root (it is then restored into the root)."""
    inside = os.path.relpath(layout.config_path, layout.root)
    if not inside.startswith(".."):
        found.config = inside.replace(os.sep, "/")
        if found.config not in found.sources:
            raise BackupError(
                f"The config file {found.config} is left out of the backup"
                " (too large, or excluded); a backup without its config"
                " cannot be restored."
            )
        return
    name = os.path.basename(layout.config_path)
    if name in found.sources:
        raise BackupError(
            f"The config in use is {layout.config_path}, but the finance"
            f" root holds another {name}: move the config into the root."
        )
    found.config = name
    _take(found=found, rel=name, path=layout.config_path)
    found.files.sort(key=lambda entry: entry.path)


@typechecked
def content_digest(*, found: Collected) -> str:
    """One hash over everything a snapshot of this root would hold: equal
    digests mean a new snapshot would add nothing."""
    listing = {
        "files": [[e.path, e.size, e.sha256] for e in found.files],
        "images": [[e.path, e.size, e.sha256] for e in found.images],
        "dirs": sorted(found.dirs),
    }
    encoded = json.dumps(listing, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@typechecked
def build_manifest(
    *,
    layout: RootLayout,
    found: Collected,
    user: str,
    version: str,
    created: datetime,
) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "user": user,
        "version": version,
        "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        # The folder the files came from: paths inside labels and photo
        # metadata start with it, a restore elsewhere rewrites them.
        "root": layout.root,
        "config": found.config,
        "folders": {
            "input": layout.input_dir,
            "processed": layout.processed_dir,
            "labels": layout.labels_dir,
        },
        "content_sha256": content_digest(found=found),
        "files": [
            {"path": e.path, "size": e.size, "sha256": e.sha256}
            for e in found.files
        ],
        "images": [
            {
                "path": e.path,
                "size": e.size,
                "sha256": e.sha256,
                "kind": e.kind,
            }
            for e in found.images
        ],
        "dirs": sorted(found.dirs),
        "left_out": [
            {"path": e.path, "reason": e.reason} for e in found.left_out
        ],
    }


@typechecked
def _tar_info(
    *, name: str, size: int, mtime: int, mode: int
) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name=name)
    info.size = size
    info.mtime = mtime
    info.mode = mode
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


@typechecked
def build_archive(*, found: Collected, manifest: dict[str, Any]) -> bytes:
    """The tar.gz of the snapshot (not yet encrypted)."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        encoded = json.dumps(manifest, indent=1, ensure_ascii=False).encode(
            "utf-8"
        )
        tar.addfile(
            _tar_info(
                name=MANIFEST_NAME, size=len(encoded), mtime=0, mode=0o600
            ),
            io.BytesIO(encoded),
        )
        for entry in found.files:
            data = found.contents[entry.path]
            mtime, mode = found.modes[entry.path]
            tar.addfile(
                _tar_info(
                    name=DATA_PREFIX + entry.path,
                    size=len(data),
                    mtime=mtime,
                    mode=mode,
                ),
                io.BytesIO(data),
            )
    packed = io.BytesIO()
    # mtime=0: the same files give the same bytes.
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=0) as zipped:
        zipped.write(raw.getvalue())
    return packed.getvalue()


@typechecked
def _open_tar(*, archive: bytes) -> tarfile.TarFile:
    try:
        return tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise BackupError("The snapshot is not a tar.gz archive.") from error


@typechecked
def read_manifest(*, archive: bytes) -> dict[str, Any]:
    """The manifest of a decrypted snapshot, checked for what this code
    relies on."""
    with _open_tar(archive=archive) as tar:
        try:
            member = tar.getmember(MANIFEST_NAME)
        except KeyError as error:
            raise BackupError("The snapshot has no manifest.json.") from error
        handle = tar.extractfile(member)
        if handle is None:
            raise BackupError("The snapshot's manifest.json is not a file.")
        try:
            manifest = json.loads(handle.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise BackupError(
                "The snapshot's manifest.json cannot be read."
            ) from error
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise BackupError("This is not a snapshot of a finance root.")
    if manifest.get("format_version") != FORMAT_VERSION:
        raise BackupError(
            "The snapshot has format version"
            f" {manifest.get('format_version')}; this program reads version"
            f" {FORMAT_VERSION}. Update hledger-preprocessor."
        )
    for key in ("files", "images", "dirs"):
        if not isinstance(manifest.get(key), list):
            raise BackupError(f"The snapshot's manifest has no {key} list.")
    for key in ("root", "config", "version", "user", "content_sha256"):
        if not isinstance(manifest.get(key), str):
            raise BackupError(f"The snapshot's manifest has no {key}.")
    for entry in manifest["files"] + manifest["images"]:
        _safe_relative(path=entry["path"])
    for path in manifest["dirs"]:
        _safe_relative(path=path)
    return manifest


@typechecked
def _safe_relative(*, path: Any) -> str:
    """A path of the manifest or the tar, refused unless it stays inside
    the folder it is restored into."""
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise BackupError(f"The snapshot holds an unusable path: {path!r}")
    parts = PurePosixPath(path).parts
    if path.startswith("/") or ".." in parts or "." in parts:
        raise BackupError(
            f"The snapshot holds a path outside the root: {path!r}"
        )
    return path


@typechecked
def restore(*, archive: bytes, target: str) -> RestoreReport:
    """Put a decrypted snapshot back as the finance root ``target``, which
    must not exist yet or be an empty folder.  All or nothing: on an error
    ``target`` is left as it was."""
    target = os.path.abspath(os.path.expanduser(target))
    if os.path.lexists(target):
        if not os.path.isdir(target) or os.path.islink(target):
            raise BackupError(f"{target} exists and is not a folder.")
        if os.listdir(target):
            raise BackupError(
                f"{target} is not empty. A restore never writes over files:"
                " restore into a new folder (--restore-to), or move this"
                " one away first."
            )
    manifest = read_manifest(archive=archive)
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".restoring-", dir=parent)
    try:
        report = _restore_into(
            archive=archive, manifest=manifest, work=work, target=target
        )
        if os.path.isdir(target):
            os.rmdir(target)
        os.rename(work, target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return report


@typechecked
def _restore_into(
    *, archive: bytes, manifest: dict[str, Any], work: str, target: str
) -> RestoreReport:
    report = RestoreReport(target=target, old_root=manifest["root"])
    expected = {entry["path"]: entry for entry in manifest["files"]}
    for folder in manifest["dirs"]:
        os.makedirs(os.path.join(work, folder), exist_ok=True)

    written = set()
    with _open_tar(archive=archive) as tar:
        for member in tar:
            if member.name == MANIFEST_NAME:
                continue
            if not member.name.startswith(DATA_PREFIX):
                raise BackupError(
                    f"The snapshot holds an unexpected entry: {member.name!r}"
                )
            rel = _safe_relative(path=member.name[len(DATA_PREFIX) :])
            if not member.isreg():
                raise BackupError(
                    f"The snapshot holds something that is not a file: {rel!r}"
                )
            entry = expected.get(rel)
            if entry is None or rel in written:
                raise BackupError(
                    f"The snapshot holds a file its manifest does not: {rel!r}"
                )
            handle = tar.extractfile(member)
            data = handle.read() if handle is not None else b""
            if (
                len(data) != entry["size"]
                or hashlib.sha256(data).hexdigest() != entry["sha256"]
            ):
                raise BackupError(f"The snapshot is damaged: {rel} differs.")
            destination = os.path.join(work, rel)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with open(destination, "wb") as file:
                file.write(data)
            os.chmod(destination, (member.mode & 0o777) | 0o600)
            os.utime(destination, (member.mtime, member.mtime))
            written.add(rel)
    missing = sorted(set(expected) - written)
    if missing:
        raise BackupError(
            f"The snapshot is damaged: {len(missing)} file(s) of its"
            f" manifest are not in it (first: {missing[0]})."
        )
    report.files = len(written)

    report.rebased_files = _rebase(
        work=work,
        files=sorted(written),
        old_root=manifest["root"],
        new_root=target,
    )
    report.config_path = os.path.join(target, manifest["config"])
    report.config_root_ok = _point_config_at(
        config_file=os.path.join(work, manifest["config"]), root=target
    )

    report.placeholders = {kind: 0 for kind in KINDS}
    for image in manifest["images"]:
        destination = os.path.join(work, image["path"])
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        with open(destination, "wb") as file:
            file.write(
                make_placeholder(sha256=image["sha256"], size=image["size"])
            )
        kind = image.get("kind") if image.get("kind") in KINDS else KINDS[-1]
        report.placeholders[kind] += 1
    return report


@typechecked
def _rebase(
    *, work: str, files: list[str], old_root: str, new_root: str
) -> int:
    """Rewrite the old root folder into the new one in labels, photo
    metadata, grouping and config.  Bytes, not text: whatever encoding
    the file has is kept.  Returns how many files changed."""
    old_root = old_root.rstrip("/")
    if old_root == new_root or len(old_root) < 2:
        return 0
    # The old root as a whole path only: /home/alex/finance, not
    # /home/alex/finance_old or /home/alex/finances.
    pattern = re.compile(
        re.escape(old_root.encode("utf-8")) + rb"(?=[/\"'\s,\]}]|\Z)"
    )
    replacement = new_root.encode("utf-8")
    changed = 0
    for rel in files:
        if not rel.lower().endswith(REBASED_EXTENSIONS):
            continue
        path = os.path.join(work, rel)
        with open(path, "rb") as file:
            before = file.read()
        after = pattern.sub(lambda _match: replacement, before)
        if after == before:
            continue
        status = os.stat(path)
        with open(path, "wb") as file:
            file.write(after)
        os.utime(path, (status.st_mtime, status.st_mtime))
        changed += 1
    return changed


@typechecked
def _point_config_at(*, config_file: str, root: str) -> bool:
    """Make the restored config name ``root`` as its finance root (it may
    have named the old one in another spelling, like ``~/finance``).
    Returns whether it does afterwards."""
    import yaml

    def names_root() -> bool:
        try:
            with open(config_file, encoding="utf-8") as file:
                config = yaml.safe_load(file)
            value = config["dir_paths"]["root_finance_path"]
        except (
            OSError,
            UnicodeDecodeError,
            yaml.YAMLError,
            KeyError,
            TypeError,
        ):
            return False
        return (
            isinstance(value, str)
            and os.path.abspath(os.path.expanduser(value)) == root
        )

    if names_root():
        return True
    try:
        with open(config_file, "rb") as file:
            before = file.read()
    except OSError:
        return False
    line = re.compile(rb"^(\s*root_finance_path\s*:[ \t]*).*$", re.MULTILINE)
    after = line.sub(
        lambda match: match.group(1) + json.dumps(root).encode("utf-8"),
        before,
        count=1,
    )
    with open(config_file, "wb") as rewritten:
        rewritten.write(after)
    return names_root()
