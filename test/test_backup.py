"""Encrypted backups of a finance root (requirements.md, BK-*).

Everything here is invented: shops, amounts, names and paths.
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
from argparse import Namespace
from datetime import datetime, timedelta, timezone

import pytest
import yaml
from hledger_core.image_placeholder import is_placeholder, read_placeholder
from PIL import Image

from hledger_preprocessor.backup import commands, repository
from hledger_preprocessor.backup.cipher import AGE_HEADER, AgePassphraseCipher
from hledger_preprocessor.backup.errors import BackupError, WrongPassphrase
from hledger_preprocessor.backup.layout import load_layout
from hledger_preprocessor.backup.photos import photos_waiting_for_relink
from hledger_preprocessor.backup.rebuild import rebuild_processed
from hledger_preprocessor.backup.relink import count_placeholders, relink
from hledger_preprocessor.backup.snapshot import (
    DATA_PREFIX,
    MANIFEST_NAME,
    build_archive,
    build_manifest,
    collect,
    read_manifest,
    restore,
)

PASSPHRASE = "seven purple walruses juggle"  # nosec B105
OTHER_PASSPHRASE = "a kettle of quiet thunder"  # nosec B105
SECRET = "TOOLSHOP-WORKBENCH-9141"  # nosec B105
T0 = datetime(2031, 3, 4, 10, 0, 0, tzinfo=timezone.utc)


class FakeCipher:
    """Stands in for age where a test is about everything but the
    encryption (age's scrypt takes over a second per call)."""

    def _key(self, passphrase: str) -> bytes:
        return hashlib.sha256(passphrase.encode()).digest()

    def encrypt(self, *, data: bytes, passphrase: str) -> bytes:
        key = self._key(passphrase)
        scrambled = bytes(b ^ key[i % 32] for i, b in enumerate(data))
        return AGE_HEADER + key + scrambled

    def decrypt(self, *, data: bytes, passphrase: str) -> bytes:
        key = self._key(passphrase)
        body = data[len(AGE_HEADER) :]
        if body[:32] != key:
            raise WrongPassphrase("wrong passphrase")
        return bytes(b ^ key[i % 32] for i, b in enumerate(body[32:]))


ANGLE = 90
CORNERS = {"x1": 0.25, "y1": 0.1, "x2": 0.75, "y2": 0.9}


def _photo(path, colour: int) -> bytes:
    """A photo with something on it, so that turning and cropping it
    gives another picture."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    picture = Image.new("RGB", (120 + colour, 80), (colour, 200, 90))
    for x in range(0, 120 + colour, 7):
        for y in range(0, 80, 5):
            picture.putpixel((x, y), ((x * 2) % 256, (y * 3) % 256, colour))
    picture.save(path, "JPEG")
    with open(path, "rb") as file:
        return file.read()


def _as_the_labeller_saves(*, raw: str, processed: str, stem: str) -> None:
    """The rotated and cropped photo of ``raw``, made with the calls
    hledger-receipt-processing makes (rotate_and_save_image,
    crop_and_save_image)."""
    Image.open(raw).rotate(-ANGLE, expand=True).save(
        f"{processed}/{stem}_rotated.jpg"
    )
    rotated = Image.open(f"{processed}/{stem}_rotated.jpg")
    width, height = rotated.size
    rotated.crop(
        (
            int(CORNERS["x1"] * width),
            int(CORNERS["y1"] * height),
            int(CORNERS["x2"] * width),
            int(CORNERS["y2"] * height),
        )
    ).save(f"{processed}/{stem}_cropped.jpg")


def _write(path, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


def make_root(base, name: str = "finance") -> str:
    """A small finance root with two receipts: one labelled, one not."""
    root = str(base / name)
    os.makedirs(root)
    _write(
        f"{root}/config.yaml",
        yaml.safe_dump(
            {
                "account_configs": [
                    {
                        "account_holder": "alex",
                        "bank": "examplebank",
                        "account_type": "checking",
                        "base_currency": "EUR",
                        "input_csv_filename": "examplebank_2030.csv",
                    }
                ],
                "dir_paths": {
                    "root_finance_path": root,
                    "working_subdir": "working_dir",
                    "receipt_images_input_dir": "receipt_images_input",
                    "receipt_images_processed_dir": "receipt_images_processed",
                    "receipt_labels_dir": "receipt_labels",
                    "hledger_plot_dir": "hledger_plots",
                    "asset_transaction_csvs_dir": "asset_transaction_csvs",
                },
                "file_names": {
                    "start_journal_filepath": "start_pos/2030.journal",
                    "categories_filename": "categories.yaml",
                    "receipt_img": {
                        "processing_metadata_ext": ".json",
                        "rotate": "_rotated",
                        "rotate_ext": ".jpg",
                        "crop": "_cropped",
                        "crop_ext": ".jpg",
                    },
                },
            }
        ),
    )
    _write(f"{root}/categories.yaml", "pastime:\n  woodwork: {}\n")
    _write(
        f"{root}/categorisation_rules.yaml",
        "rules:\n- category: pastime:woodwork\n  when:\n"
        "  - {field: payee, op: contains, value: Toolshop}\n",
    )
    _write(f"{root}/tags.yaml", "tags:\n- name: workbench\n")
    _write(f"{root}/traceability.yaml", "accounts: []\n")
    _write(f"{root}/transaction_tags.yaml", "transactions: []\n")
    _write(
        f"{root}/examplebank_2030.csv",
        f"date,amount,text\n2030-05-16,-42.17,{SECRET}\n",
    )
    _write(f"{root}/start_pos/2030.journal", "2030-01-01 opening\n")
    os.makedirs(f"{root}/asset_transaction_csvs")  # empty, must come back

    raw_1 = f"{root}/receipt_images_input/IMG_0001.jpg"
    raw_2 = f"{root}/receipt_images_input/IMG_0002.jpg"
    _photo(raw_1, 10)
    _photo(raw_2, 20)
    processed = f"{root}/receipt_images_processed"
    os.makedirs(processed)
    for stem, raw in (("IMG_0001", raw_1), ("IMG_0002", raw_2)):
        _as_the_labeller_saves(raw=raw, processed=processed, stem=stem)
        _write(
            f"{processed}/{stem}.json",
            json.dumps(
                {
                    "operations": [
                        {
                            "type": "rotate",
                            "applied": True,
                            "angle_degrees": ANGLE,
                        },
                        {
                            "type": "crop",
                            "applied": True,
                            "coordinates": CORNERS,
                        },
                    ],
                    "original_path": raw,
                    "rotated_path": f"{processed}/{stem}_rotated.jpg",
                    "cropped_path": f"{processed}/{stem}_cropped.jpg",
                },
                indent=2,
            ),
        )
    with open(f"{processed}/IMG_0001_cropped.jpg", "rb") as file:
        cropped_1 = file.read()
    _write(
        f"{processed}/image_grouping.json",
        json.dumps([[raw_1], [raw_2]], indent=2),
    )
    label_dir = f"{root}/receipt_labels/{hashlib.sha256(cropped_1).hexdigest()}"
    _write(
        f"{label_dir}/receipt_image_to_obj_label.json",
        json.dumps(
            {
                "raw_img_filepaths": [raw_1],
                "shop_identifier": {"name": "Toolshop"},
                "receipt_category": "pastime:woodwork",
            },
            indent=4,
        ),
    )
    # Made again by the pipeline: not in a backup.
    _write(f"{root}/working_dir/import/2030.journal", "generated\n")
    _write(f"{root}/hledger_plots/plot.svg", "<svg/>\n")
    return root


def backup_args(root: str, repo: str, user: str = "alex", **more) -> Namespace:
    values = dict(
        config=f"{root}/config.yaml",
        backup=True,
        backup_repo=repo,
        backup_user=user,
        push=False,
    )
    values.update(more)
    return Namespace(**values)


def restore_args(repo: str, user: str, target: str, **more) -> Namespace:
    values = dict(
        config=None,
        restore=True,
        backup_repo=repo,
        backup_user=user,
        backup_version=None,
        restore_to=target,
    )
    values.update(more)
    return Namespace(**values)


def files_of(folder: str) -> dict:
    """Relative path → bytes of every file in a folder."""
    found = {}
    for dirpath, _dirnames, filenames in os.walk(folder):
        for name in filenames:
            path = os.path.join(dirpath, name)
            with open(path, "rb") as file:
                found[os.path.relpath(path, folder)] = file.read()
    return found


@pytest.fixture
def repo(tmp_path) -> str:
    path = tmp_path / "finance-backups"
    path.mkdir()
    return str(path)


@pytest.fixture
def passphrase(monkeypatch) -> str:
    monkeypatch.setenv(commands.PASSPHRASE_ENV, PASSPHRASE)
    return PASSPHRASE


# ----------------------------------------------------------------------
# What a snapshot holds
# ----------------------------------------------------------------------


def test_snapshot_holds_the_private_files_and_only_lists_the_photos(tmp_path):
    root = make_root(tmp_path)
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    found = collect(layout=layout)
    paths = {entry.path for entry in found.files}

    for expected in (
        "config.yaml",
        "categories.yaml",
        "categorisation_rules.yaml",
        "tags.yaml",
        "traceability.yaml",
        "transaction_tags.yaml",
        "examplebank_2030.csv",
        "start_pos/2030.journal",
        "receipt_images_processed/IMG_0001.json",
        "receipt_images_processed/image_grouping.json",
    ):
        assert expected in paths
    assert any(path.startswith("receipt_labels/") for path in paths)
    assert not any(path.endswith(".jpg") for path in paths)
    assert not any(path.startswith("working_dir") for path in paths)
    assert not any(path.startswith("hledger_plots") for path in paths)

    kinds = {entry.path: entry.kind for entry in found.images}
    assert kinds == {
        "receipt_images_input/IMG_0001.jpg": "original",
        "receipt_images_input/IMG_0002.jpg": "original",
        "receipt_images_processed/IMG_0001_rotated.jpg": "rotated",
        "receipt_images_processed/IMG_0001_cropped.jpg": "cropped",
        "receipt_images_processed/IMG_0002_rotated.jpg": "rotated",
        "receipt_images_processed/IMG_0002_cropped.jpg": "cropped",
    }
    for entry in found.images:
        with open(f"{root}/{entry.path}", "rb") as file:
            data = file.read()
        assert entry.sha256 == hashlib.sha256(data).hexdigest()
        assert entry.size == len(data)

    left_out = {entry.path: entry.reason for entry in found.left_out}
    assert left_out["working_dir/"] == "made again by the pipeline"
    assert left_out["hledger_plots/"] == "made again by the pipeline"


def test_excludes_and_size_limit_of_the_config(tmp_path):
    root = make_root(tmp_path)
    _write(f"{root}/old_copy/categories.yaml", "old: {}\n")
    _write(f"{root}/notes.bak", "x\n")
    _write(f"{root}/huge.bin", "x" * (2 * 1024 * 1024))
    with open(f"{root}/config.yaml", "a", encoding="utf-8") as file:
        file.write(
            "backup:\n  repo: ~/somewhere\n  user: alex\n"
            "  exclude: [old_copy, '*.bak']\n  max_file_mb: 1\n"
        )
    layout, settings = load_layout(config_path=f"{root}/config.yaml")
    assert settings.user == "alex"
    assert settings.repo == os.path.expanduser("~/somewhere")
    found = collect(layout=layout)
    paths = {entry.path for entry in found.files}
    assert "old_copy/categories.yaml" not in paths
    assert "notes.bak" not in paths
    assert "huge.bin" not in paths
    left_out = {entry.path: entry.reason for entry in found.left_out}
    assert "excluded" in left_out["old_copy/"]
    assert "excluded" in left_out["notes.bak"]
    assert left_out["huge.bin"] == "larger than 1 MB"


def test_a_config_outside_the_root_is_in_the_snapshot(tmp_path):
    root = make_root(tmp_path)
    outside = tmp_path / "elsewhere" / "config.yaml"
    outside.parent.mkdir()
    shutil.move(f"{root}/config.yaml", outside)
    layout, _settings = load_layout(config_path=str(outside))
    found = collect(layout=layout)
    assert found.config == "config.yaml"
    assert found.sources["config.yaml"] == str(outside)


# ----------------------------------------------------------------------
# Backup and restore
# ----------------------------------------------------------------------


def test_backup_then_restore_gives_the_same_root_back(
    tmp_path, repo, passphrase, capsys
):
    root = make_root(tmp_path)
    before = files_of(root)

    assert (
        commands.run_backup(
            args=backup_args(root, repo), cipher=FakeCipher(), now=T0
        )
        == 0
    )
    snapshot = f"{repo}/users/alex/20310304T100000Z.tar.gz.age"
    assert os.path.isfile(snapshot)
    assert os.path.isfile(f"{repo}/README.md")

    shutil.rmtree(root)  # the laptop is in the water
    assert (
        commands.run_restore(
            args=restore_args(repo, "alex", root), cipher=FakeCipher()
        )
        == 0
    )

    after = files_of(root)
    for path, data in before.items():
        if path.endswith(".jpg"):
            assert is_placeholder(path=f"{root}/{path}")
            stand_in = read_placeholder(path=f"{root}/{path}")
            assert stand_in.sha256 == hashlib.sha256(data).hexdigest()
            assert stand_in.size == len(data)
        elif path.startswith(("working_dir", "hledger_plots")):
            assert path not in after
        else:
            assert after[path] == data, path
    assert os.path.isdir(f"{root}/asset_transaction_csvs")
    out = capsys.readouterr().out
    assert "6 photos are placeholders" in out
    assert "--relink-images" in out


def test_restore_into_another_folder_rewrites_the_paths(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    _write(
        f"{root}/notes.json",
        json.dumps(
            {
                "inside": f"{root}/x.jpg",
                "exact": root,
                # Starts with the root's name, but is another folder.
                "sibling": f"{root}_old/x.jpg",
            }
        ),
    )
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    target = str(tmp_path / "new laptop" / "money")
    commands.run_restore(
        args=restore_args(repo, "alex", target), cipher=FakeCipher()
    )

    with open(f"{target}/config.yaml", encoding="utf-8") as file:
        config = yaml.safe_load(file)
    assert config["dir_paths"]["root_finance_path"] == target
    with open(f"{target}/notes.json", encoding="utf-8") as file:
        assert json.load(file) == {
            "inside": f"{target}/x.jpg",
            "exact": target,
            "sibling": f"{root}_old/x.jpg",
        }

    labels = [
        path
        for path in files_of(target)
        if path.endswith("receipt_image_to_obj_label.json")
    ]
    with open(f"{target}/{labels[0]}", encoding="utf-8") as file:
        label = json.load(file)
    assert label["raw_img_filepaths"] == [
        f"{target}/receipt_images_input/IMG_0001.jpg"
    ]
    with open(
        f"{target}/receipt_images_processed/image_grouping.json",
        encoding="utf-8",
    ) as file:
        assert json.load(file) == [
            [f"{target}/receipt_images_input/IMG_0001.jpg"],
            [f"{target}/receipt_images_input/IMG_0002.jpg"],
        ]
    with open(
        f"{target}/receipt_images_processed/IMG_0002.json", encoding="utf-8"
    ) as file:
        metadata = json.load(file)
    assert (
        metadata["cropped_path"]
        == f"{target}/receipt_images_processed/IMG_0002_cropped.jpg"
    )
    # The bank's own file is never rewritten.
    with open(f"{target}/examplebank_2030.csv", "rb") as file:
        with open(f"{root}/examplebank_2030.csv", "rb") as original:
            assert file.read() == original.read()
    # The restored root loads as a root.
    layout, _settings = load_layout(config_path=f"{target}/config.yaml")
    assert layout.root == target


def test_restore_never_writes_over_files(tmp_path, repo, passphrase):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    before = files_of(root)
    with pytest.raises(BackupError, match="not empty"):
        commands.run_restore(
            args=restore_args(repo, "alex", root), cipher=FakeCipher()
        )
    assert files_of(root) == before
    # An empty folder is fine.
    empty = tmp_path / "empty"
    empty.mkdir()
    commands.run_restore(
        args=restore_args(repo, "alex", str(empty)), cipher=FakeCipher()
    )
    assert os.path.isfile(empty / "categories.yaml")


def test_restore_without_restore_to_goes_where_the_backup_came_from(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", None), cipher=FakeCipher()
    )
    assert os.path.isfile(f"{root}/categories.yaml")


def test_newest_version_is_restored_unless_another_is_asked(
    tmp_path, repo, passphrase, capsys
):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    _write(f"{root}/categories.yaml", "pastime:\n  woodwork: {}\n  kites: {}\n")
    commands.run_backup(
        args=backup_args(root, repo),
        cipher=FakeCipher(),
        now=T0 + timedelta(days=30),
    )
    versions = [
        s.version for s in repository.list_snapshots(repo=repo, user="alex")
    ]
    assert versions == ["20310304T100000Z", "20310403T100000Z"]

    newest = str(tmp_path / "newest")
    commands.run_restore(
        args=restore_args(repo, "alex", newest), cipher=FakeCipher()
    )
    with open(f"{newest}/categories.yaml", encoding="utf-8") as file:
        assert "kites" in file.read()

    older = str(tmp_path / "older")
    commands.run_restore(
        args=restore_args(
            repo, "alex", older, backup_version="20310304T100000Z"
        ),
        cipher=FakeCipher(),
    )
    with open(f"{older}/categories.yaml", encoding="utf-8") as file:
        assert "kites" not in file.read()

    capsys.readouterr()
    commands.run_list_backups(
        args=Namespace(config=None, backup_repo=repo, backup_user=None)
    )
    out = capsys.readouterr().out
    assert "alex: 2 snapshot(s)" in out
    assert "20310403T100000Z" in out and "<- newest" in out


def test_no_new_snapshot_when_nothing_changed(
    tmp_path, repo, passphrase, capsys
):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    # Running the pipeline again changes only what it makes itself.
    _write(f"{root}/working_dir/import/2030.journal", "generated again\n")
    commands.run_backup(
        args=backup_args(root, repo),
        cipher=FakeCipher(),
        now=T0 + timedelta(hours=1),
    )
    assert len(repository.list_snapshots(repo=repo, user="alex")) == 1
    assert "Nothing changed" in capsys.readouterr().out


# ----------------------------------------------------------------------
# Several users, passphrases
# ----------------------------------------------------------------------


def test_each_user_has_their_own_versions_and_passphrase(
    tmp_path, repo, monkeypatch
):
    root_alex = make_root(tmp_path, "finance_alex")
    root_robin = make_root(tmp_path, "finance_robin")
    _write(f"{root_robin}/categories.yaml", "garden:\n  seeds: {}\n")

    monkeypatch.setenv(commands.PASSPHRASE_ENV, PASSPHRASE)
    commands.run_backup(
        args=backup_args(root_alex, repo, "alex"), cipher=FakeCipher(), now=T0
    )
    monkeypatch.setenv(commands.PASSPHRASE_ENV, OTHER_PASSPHRASE)
    commands.run_backup(
        args=backup_args(root_robin, repo, "robin"),
        cipher=FakeCipher(),
        now=T0 + timedelta(minutes=5),
    )

    assert repository.list_users(repo=repo) == ["alex", "robin"]
    assert len(repository.list_snapshots(repo=repo, user="alex")) == 1
    assert len(repository.list_snapshots(repo=repo, user="robin")) == 1

    # Robin's passphrase opens Robin's backup, not Alex's.
    target = str(tmp_path / "robin_restored")
    commands.run_restore(
        args=restore_args(repo, "robin", target), cipher=FakeCipher()
    )
    with open(f"{target}/categories.yaml", encoding="utf-8") as file:
        assert "seeds" in file.read()
    with pytest.raises(WrongPassphrase):
        commands.run_restore(
            args=restore_args(repo, "alex", str(tmp_path / "stolen")),
            cipher=FakeCipher(),
        )
    assert not os.path.exists(tmp_path / "stolen")


def test_the_user_must_be_named_when_the_repository_has_several(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo, "alex"), cipher=FakeCipher(), now=T0
    )
    # One user: no need to name them.
    alone = str(tmp_path / "alone")
    commands.run_restore(
        args=restore_args(repo, None, alone), cipher=FakeCipher()
    )
    assert os.path.isfile(f"{alone}/categories.yaml")

    commands.run_backup(
        args=backup_args(root, repo, "robin"),
        cipher=FakeCipher(),
        now=T0 + timedelta(minutes=1),
    )
    with pytest.raises(BackupError, match="alex, robin"):
        commands.run_restore(
            args=restore_args(repo, None, str(tmp_path / "which")),
            cipher=FakeCipher(),
        )


@pytest.mark.parametrize("name", ["Alex", "a b", "../alex", "", "x" * 33])
def test_user_names_that_cannot_be_folders_are_refused(name):
    with pytest.raises(BackupError):
        repository.check_user(user=name)


def test_a_short_first_passphrase_is_refused(tmp_path, repo, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.setenv(commands.PASSPHRASE_ENV, "hunter2")
    with pytest.raises(BackupError, match="at least 16"):
        commands.run_backup(
            args=backup_args(root, repo), cipher=FakeCipher(), now=T0
        )
    assert repository.list_snapshots(repo=repo, user="alex") == []


def test_a_mistyped_passphrase_writes_nothing(tmp_path, repo, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.setenv(commands.PASSPHRASE_ENV, PASSPHRASE)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    _write(f"{root}/tags.yaml", "tags:\n- name: kite-regatta\n")
    monkeypatch.setenv(commands.PASSPHRASE_ENV, PASSPHRASE + "x")
    with pytest.raises(BackupError, match="does not open your latest backup"):
        commands.run_backup(
            args=backup_args(root, repo),
            cipher=FakeCipher(),
            now=T0 + timedelta(days=1),
        )
    assert len(repository.list_snapshots(repo=repo, user="alex")) == 1


def test_a_new_passphrase_has_to_be_asked_for_in_words(
    tmp_path, repo, monkeypatch
):
    root = make_root(tmp_path)
    monkeypatch.setenv(commands.PASSPHRASE_ENV, PASSPHRASE)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    _write(f"{root}/tags.yaml", "tags:\n- name: kite-regatta\n")

    monkeypatch.delenv(commands.PASSPHRASE_ENV)
    monkeypatch.setattr(
        commands.getpass, "getpass", lambda _p: OTHER_PASSPHRASE
    )
    # Enter: a typo, stop.
    with pytest.raises(BackupError, match="Nothing was written"):
        commands.run_backup(
            args=backup_args(root, repo),
            cipher=FakeCipher(),
            now=T0 + timedelta(days=1),
            ask=lambda _question: "",
        )
    assert len(repository.list_snapshots(repo=repo, user="alex")) == 1
    # The words: from now on the new passphrase.
    commands.run_backup(
        args=backup_args(root, repo),
        cipher=FakeCipher(),
        now=T0 + timedelta(days=1),
        ask=lambda _question: "new passphrase",
    )
    snapshots = repository.list_snapshots(repo=repo, user="alex")
    assert len(snapshots) == 2
    with open(snapshots[-1].path, "rb") as file:
        FakeCipher().decrypt(data=file.read(), passphrase=OTHER_PASSPHRASE)


def test_repository_and_finance_root_must_be_apart(tmp_path, passphrase):
    root = make_root(tmp_path)
    inside = f"{root}/backups"
    os.makedirs(inside)
    with pytest.raises(BackupError, match="separate folders"):
        commands.run_backup(
            args=backup_args(root, inside), cipher=FakeCipher(), now=T0
        )
    with pytest.raises(BackupError, match="separate folders"):
        commands.run_backup(
            args=backup_args(root, str(tmp_path)), cipher=FakeCipher(), now=T0
        )


# ----------------------------------------------------------------------
# A snapshot that was tampered with
# ----------------------------------------------------------------------


def _snapshot_archive(root: str, version: str = "20310304T100000Z") -> tuple:
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    found = collect(layout=layout)
    manifest = build_manifest(
        layout=layout, found=found, user="alex", version=version, created=T0
    )
    return found, manifest


def _archive_with(manifest: dict, members: dict) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tar:
        encoded = json.dumps(manifest).encode()
        info = tarfile.TarInfo(MANIFEST_NAME)
        info.size = len(encoded)
        tar.addfile(info, io.BytesIO(encoded))
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return raw.getvalue()


def test_a_path_out_of_the_root_is_refused(tmp_path):
    root = make_root(tmp_path)
    _found, manifest = _snapshot_archive(root)
    evil = b"gotcha"
    manifest["files"] = [
        {
            "path": "../escaped.txt",
            "size": len(evil),
            "sha256": hashlib.sha256(evil).hexdigest(),
        }
    ]
    archive = _archive_with(manifest, {DATA_PREFIX + "../escaped.txt": evil})
    with pytest.raises(BackupError, match="outside the root"):
        restore(archive=archive, target=str(tmp_path / "target"))
    assert not os.path.exists(tmp_path / "escaped.txt")
    assert not os.path.exists(tmp_path / "target")


def test_a_file_that_differs_from_the_manifest_is_refused(tmp_path):
    root = make_root(tmp_path)
    found, manifest = _snapshot_archive(root)
    members = {
        DATA_PREFIX + entry.path: found.contents[entry.path]
        for entry in found.files
    }
    members[DATA_PREFIX + "categories.yaml"] = (
        b"pastime:\n  woodwork: {}\n".replace(b"woodwork", b"woodworm")
    )
    with pytest.raises(BackupError, match="damaged"):
        restore(
            archive=_archive_with(manifest, members),
            target=str(tmp_path / "target"),
        )
    # All or nothing.
    assert not os.path.exists(tmp_path / "target")
    assert [p for p in os.listdir(tmp_path) if p.startswith(".restoring")] == []


def test_a_renamed_snapshot_is_refused(tmp_path, repo, passphrase):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    old = f"{repo}/users/alex/20310304T100000Z.tar.gz.age"
    # Somebody passes the old snapshot off as a newer one.
    shutil.copy(old, f"{repo}/users/alex/20320101T000000Z.tar.gz.age")
    with pytest.raises(BackupError, match="not what its name says"):
        commands.run_restore(
            args=restore_args(repo, "alex", str(tmp_path / "target")),
            cipher=FakeCipher(),
        )


# ----------------------------------------------------------------------
# Photos: placeholders and --relink-images
# ----------------------------------------------------------------------


def _scrambled_copy(root: str, folder: str, only=None) -> int:
    """Copy the root's photos to ``folder`` under meaningless names in
    meaningless subfolders, between files that are not wanted."""
    copied = 0
    for number, (path, data) in enumerate(sorted(files_of(root).items())):
        if not path.endswith(".jpg") or (only and only not in path):
            continue
        place = f"{folder}/dump{number % 2}/DCIM/{number:04d}.dat"
        os.makedirs(os.path.dirname(place), exist_ok=True)
        with open(place, "wb") as file:
            file.write(data)
        copied += 1
    _photo(f"{folder}/dump0/lighthouse.jpg", 99)
    _write(f"{folder}/dump1/notes.txt", "not a photo\n")
    return copied


def test_relink_finds_scrambled_photos_by_their_hash(
    tmp_path, repo, passphrase, capsys
):
    root = make_root(tmp_path)
    photos = {p: d for p, d in files_of(root).items() if p.endswith(".jpg")}
    scrambled = str(tmp_path / "old disk")
    assert _scrambled_copy(root, scrambled) == 6
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    assert sum(count_placeholders(layout=layout).values()) == 6
    before_sources = files_of(scrambled)

    capsys.readouterr()
    assert (
        commands.run_relink_images(
            args=Namespace(
                config=f"{root}/config.yaml", relink_images=[scrambled]
            )
        )
        == 0
    )
    out = capsys.readouterr().out
    assert (
        "Put back 6 photos found by their SHA-256: 2 original, 2 rotated,"
        " 2 cropped"
        in out
    )
    assert "Every photo is back." in out

    for path, data in photos.items():
        with open(f"{root}/{path}", "rb") as file:
            assert file.read() == data, path
    assert sum(count_placeholders(layout=layout).values()) == 0
    # The folder that was searched is left as it was.
    assert files_of(scrambled) == before_sources
    # The label is found again by the hash of the cropped photo.
    with open(
        f"{root}/receipt_images_processed/IMG_0001_cropped.jpg", "rb"
    ) as f:
        folder = hashlib.sha256(f.read()).hexdigest()
    assert os.path.isfile(
        f"{root}/receipt_labels/{folder}/receipt_image_to_obj_label.json"
    )


def test_relink_with_only_the_originals_and_a_backup_in_between(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    identities = {
        path: hashlib.sha256(data).hexdigest()
        for path, data in files_of(root).items()
        if path.endswith(".jpg")
    }
    phone = str(tmp_path / "phone")
    assert _scrambled_copy(root, phone, only="receipt_images_input") == 2
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")

    report = relink(layout=layout, sources=[phone])
    assert report.restored == {
        "original": 2,
        "rotated": 0,
        "cropped": 0,
        "other": 0,
    }
    assert report.still_missing == {
        "original": 0,
        "rotated": 2,
        "cropped": 2,
        "other": 0,
    }

    # A backup made now still knows the photos that are not back yet.
    _write(f"{root}/tags.yaml", "tags:\n- name: kite-regatta\n")
    commands.run_backup(
        args=backup_args(root, repo),
        cipher=FakeCipher(),
        now=T0 + timedelta(days=2),
    )
    latest = repository.find_snapshot(repo=repo, user="alex")
    with open(latest.path, "rb") as file:
        manifest = read_manifest(
            archive=FakeCipher().decrypt(
                data=file.read(), passphrase=PASSPHRASE
            )
        )
    assert {
        image["path"]: image["sha256"] for image in manifest["images"]
    } == identities


def test_relinking_photos_alone_needs_no_new_snapshot(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    scrambled = str(tmp_path / "old disk")
    _scrambled_copy(root, scrambled)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    relink(layout=layout, sources=[scrambled])
    commands.run_backup(
        args=backup_args(root, repo),
        cipher=FakeCipher(),
        now=T0 + timedelta(days=2),
    )
    assert len(repository.list_snapshots(repo=repo, user="alex")) == 1


def test_unlabelled_receipts_wait_for_their_photos(tmp_path, repo, passphrase):
    root = make_root(tmp_path)
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    raw_1 = f"{root}/receipt_images_input/IMG_0001.jpg"  # labelled
    raw_2 = f"{root}/receipt_images_input/IMG_0002.jpg"  # not labelled
    both = [raw_1, raw_2]
    assert photos_waiting_for_relink(
        raw_paths=both, placeholders=set(both), labelled={raw_1}
    ) == {raw_2}
    # Two photos of one receipt: labelled together, waiting together.
    assert (
        photos_waiting_for_relink(
            raw_paths=both,
            placeholders=set(both),
            labelled={raw_1},
            groups=[[raw_1, raw_2]],
        )
        == set()
    )
    assert photos_waiting_for_relink(
        raw_paths=both,
        placeholders={raw_2},
        labelled=set(),
        groups=[[raw_1, raw_2]],
    ) == {raw_1, raw_2}
    # A photo that is back, with its rotated and cropped version, never
    # waits.
    assert (
        photos_waiting_for_relink(
            raw_paths=both, placeholders=set(), labelled=set()
        )
        == set()
    )


def test_a_photo_waits_while_its_cropped_version_is_a_placeholder(
    tmp_path, repo, passphrase
):
    from types import SimpleNamespace

    from hledger_preprocessor.backup.photos import _has_a_placeholder

    root = make_root(tmp_path)
    phone = str(tmp_path / "phone")
    _scrambled_copy(root, phone, only="receipt_images_input")
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    config = SimpleNamespace(
        file_names=SimpleNamespace(
            receipt_img=SimpleNamespace(
                rotate="_rotated",
                rotate_ext=".jpg",
                crop="_cropped",
                crop_ext=".jpg",
            )
        ),
        dir_paths=SimpleNamespace(
            get_path=lambda name, absolute: f"{root}/receipt_images_processed"
        ),
    )
    raw_2 = f"{root}/receipt_images_input/IMG_0002.jpg"
    assert _has_a_placeholder(config=config, raw_path=raw_2)
    relink(layout=layout, sources=[phone])  # the original is back ...
    assert not is_placeholder(path=raw_2)
    assert _has_a_placeholder(config=config, raw_path=raw_2)  # ... not all
    rebuild_processed(layout=layout)
    assert not _has_a_placeholder(config=config, raw_path=raw_2)


def test_rotated_and_cropped_photos_are_made_again_from_the_originals(
    tmp_path, repo, passphrase, capsys
):
    """A phone has the photos as they were taken, nothing else."""
    root = make_root(tmp_path)
    photos = {p: d for p, d in files_of(root).items() if p.endswith(".jpg")}
    phone = str(tmp_path / "phone")
    assert _scrambled_copy(root, phone, only="receipt_images_input") == 2
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    capsys.readouterr()
    commands.run_relink_images(
        args=Namespace(config=f"{root}/config.yaml", relink_images=[phone])
    )
    out = capsys.readouterr().out
    assert "2 original, 0 rotated, 0 cropped" in out
    assert (
        "Made 4 again (2 rotated, 2 cropped): 4 have the same bytes as before."
        in out
    )
    assert "Every photo is back." in out
    for path, data in photos.items():
        with open(f"{root}/{path}", "rb") as file:
            assert file.read() == data, path
    # Turned a quarter: the sides have changed places.
    original = Image.open(f"{root}/receipt_images_input/IMG_0001.jpg")
    rotated = Image.open(
        f"{root}/receipt_images_processed/IMG_0001_rotated.jpg"
    )
    assert rotated.size == (original.size[1], original.size[0])


def test_a_photo_made_again_with_other_bytes_is_said_so(
    tmp_path, repo, passphrase
):
    root = make_root(tmp_path)
    # As if another Pillow had written the cropped photo of then.
    cropped = f"{root}/receipt_images_processed/IMG_0002_cropped.jpg"
    Image.open(cropped).save(cropped, "JPEG", quality=31)
    # And one photo whose metadata is gone.
    os.unlink(f"{root}/receipt_images_processed/IMG_0001.json")
    phone = str(tmp_path / "phone")
    _scrambled_copy(root, phone, only="receipt_images_input")
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    layout, _settings = load_layout(config_path=f"{root}/config.yaml")
    relink(layout=layout, sources=[phone])

    report = rebuild_processed(layout=layout)

    assert report.identical == {"rotated": 1, "cropped": 0}
    assert report.remade == {"rotated": 0, "cropped": 1}
    assert not is_placeholder(path=cropped)
    Image.open(cropped).verify()
    # Without metadata nobody knows how the photo was turned and cut.
    assert count_placeholders(layout=layout) == {
        "original": 0,
        "rotated": 1,
        "cropped": 1,
        "other": 0,
    }


# ----------------------------------------------------------------------
# git
# ----------------------------------------------------------------------


def _git(folder: str, *arguments: str) -> str:
    done = subprocess.run(
        ["git", "-C", folder, *arguments],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.org",
        },
    )
    return done.stdout


@pytest.fixture
def git_identity(monkeypatch):
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.org")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.org")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


def test_backup_commits_only_the_snapshot(
    tmp_path, repo, passphrase, git_identity, capsys
):
    root = make_root(tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(f"{repo}/unrelated.txt", "somebody's unfinished work\n")
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )

    committed = _git(repo, "show", "--name-only", "--format=%s", "HEAD").split()
    assert committed[:3] == ["backup:", "alex", "20310304T100000Z"]
    assert sorted(committed[3:]) == [
        "README.md",
        "users/alex/20310304T100000Z.tar.gz.age",
    ]
    assert "?? unrelated.txt" in _git(repo, "status", "--porcelain")
    assert "NOT pushed" in capsys.readouterr().out


def test_two_users_push_to_one_repository(
    tmp_path, passphrase, git_identity, monkeypatch
):
    remote = str(tmp_path / "remote.git")
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", remote], check=True
    )
    clones = {}
    for user in ("alex", "robin"):
        clones[user] = str(tmp_path / f"clone_{user}")
        subprocess.run(["git", "clone", "-q", remote, clones[user]], check=True)
    root_alex = make_root(tmp_path, "finance_alex")
    root_robin = make_root(tmp_path, "finance_robin")

    commands.run_backup(
        args=backup_args(root_alex, clones["alex"], "alex", push=True),
        cipher=FakeCipher(),
        now=T0,
    )
    # Robin's clone does not have Alex's snapshot yet.
    monkeypatch.setenv(commands.PASSPHRASE_ENV, OTHER_PASSPHRASE)
    commands.run_backup(
        args=backup_args(root_robin, clones["robin"], "robin", push=True),
        cipher=FakeCipher(),
        now=T0 + timedelta(minutes=3),
    )
    pushed = _git(remote, "ls-tree", "-r", "--name-only", "main").split()
    assert "users/alex/20310304T100000Z.tar.gz.age" in pushed
    assert "users/robin/20310304T100300Z.tar.gz.age" in pushed

    # A new laptop: clone, restore.
    fresh = str(tmp_path / "fresh")
    subprocess.run(["git", "clone", "-q", remote, fresh], check=True)
    target = str(tmp_path / "robin_new_laptop")
    commands.run_restore(
        args=restore_args(fresh, "robin", target), cipher=FakeCipher()
    )
    assert os.path.isfile(f"{target}/categories.yaml")


# ----------------------------------------------------------------------
# The real encryption
# ----------------------------------------------------------------------


def test_snapshot_is_an_age_file_that_shows_nothing(tmp_path, repo, passphrase):
    root = make_root(tmp_path)
    commands.run_backup(args=backup_args(root, repo), now=T0)
    snapshot = repository.find_snapshot(repo=repo, user="alex")
    with open(snapshot.path, "rb") as file:
        encrypted = file.read()
    assert encrypted.startswith(AGE_HEADER + b"-> scrypt ")
    for readable in (SECRET, "Toolshop", "woodwork", "IMG_0001", root):
        assert readable.encode() not in encrypted

    with pytest.raises(WrongPassphrase):
        AgePassphraseCipher().decrypt(
            data=encrypted, passphrase=PASSPHRASE[::-1]
        )
    # One flipped bit: refused, not half restored.
    damaged = bytearray(encrypted)
    damaged[-10] ^= 1
    with pytest.raises(BackupError):
        AgePassphraseCipher().decrypt(
            data=bytes(damaged), passphrase=PASSPHRASE
        )

    target = str(tmp_path / "restored")
    commands.run_restore(args=restore_args(repo, "alex", target))
    with open(f"{target}/examplebank_2030.csv", encoding="utf-8") as file:
        assert SECRET in file.read()


def test_the_stock_age_program_opens_a_snapshot(tmp_path, repo, passphrase):
    """BK: restoring by hand needs nothing but age and tar."""
    age = shutil.which("age")
    pexpect = pytest.importorskip("pexpect")
    if age is None:
        pytest.skip("the age program is not installed")
    root = make_root(tmp_path)
    commands.run_backup(args=backup_args(root, repo), now=T0)
    snapshot = repository.find_snapshot(repo=repo, user="alex")
    plain = str(tmp_path / "snapshot.tar.gz")

    # age asks for the passphrase on the terminal only.
    child = pexpect.spawn(
        age, ["--decrypt", "--output", plain, snapshot.path], timeout=120
    )
    child.expect("passphrase")
    child.sendline(PASSPHRASE)
    child.expect(pexpect.EOF)
    child.close()
    assert child.exitstatus == 0

    with tarfile.open(plain, "r:gz") as tar:
        names = tar.getnames()
        assert names[0] == MANIFEST_NAME
        assert DATA_PREFIX + "categories.yaml" in names
        manifest = json.load(tar.extractfile(MANIFEST_NAME))
        bank = tar.extractfile(DATA_PREFIX + "examplebank_2030.csv").read()
    assert SECRET.encode() in bank
    assert len(manifest["images"]) == 6


def test_a_file_saved_during_the_backup_does_no_harm(tmp_path):
    """A TUI that is still open saves at every key: the snapshot holds the
    file as it was read, whole, and restores."""
    root = make_root(tmp_path)
    found, manifest = _snapshot_archive(root)
    _write(f"{root}/tags.yaml", "tags:\n- name: saved-in-between\n")
    archive = build_archive(found=found, manifest=manifest)
    target = str(tmp_path / "restored")
    restore(archive=archive, target=target)
    with open(f"{target}/tags.yaml", encoding="utf-8") as file:
        assert file.read() == "tags:\n- name: workbench\n"


def test_training_says_when_photos_are_still_placeholders(
    tmp_path, repo, passphrase, capsys
):
    from hledger_preprocessor.backup.photos import warn_before_training

    root = make_root(tmp_path)
    assert warn_before_training(config_path=f"{root}/config.yaml") == 0
    assert capsys.readouterr().out == ""
    commands.run_backup(
        args=backup_args(root, repo), cipher=FakeCipher(), now=T0
    )
    shutil.rmtree(root)
    commands.run_restore(
        args=restore_args(repo, "alex", root), cipher=FakeCipher()
    )
    capsys.readouterr()
    assert warn_before_training(config_path=f"{root}/config.yaml") == 6
    assert "6 receipt photo(s) are placeholders" in capsys.readouterr().out
