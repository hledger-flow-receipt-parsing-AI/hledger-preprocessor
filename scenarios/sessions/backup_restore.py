"""The backup session: what its invented folders hold, and its facts.

``setup`` turns the card-receipt books into books a backup has real work
on, and builds the three places the story needs beside them:

    <base>/home/finance            the books (the session's finance root)
    <base>/home/finance-backups    this laptop's clone of the backup repository
    <base>/home/phone              the phone: its photos, under its own names
    <base>/online/finance-backups.git
                                   the private repository both people push
                                   to (a bare git repository on this disk)

* the receipt photo is a photo again: the rendered receipt lying on a
  table, taken with the phone held sideways.  The rotated and the cropped
  photo and the note of how they were made (``<photo>.json``) are made
  with the same calls the labeller makes on Enter in its rotate and crop
  windows (hledger-receipt-processing ``rotate_and_save_image``,
  ``crop_and_save_image``);
* another person (``sam``) has two snapshots in the repository already,
  written by the real ``run_backup`` of other invented books with another
  passphrase;
* the phone holds the photo as it was taken, under the phone's own name
  in a subfolder, between other pictures and a video.

``collect`` reads the facts back: the numbers the program printed in each
step (they are its own report) and what the repository and the restored
books hold at the end.  Nothing in them depends on the time of the run or
on where the session's folder is.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

import yaml

USER = "alex"
OTHER_USER = "sam"
# Invented; another person's, never typed in the session.
OTHER_PASSPHRASE = "seven quiet kettles hum at dawn"  # nosec B105
PHOTO_STEM = "ekoplaza_card"
# The phone was held sideways: one turn to the right puts the receipt
# upright ("r" in the rotate window), then the table is cut away.
ANGLE = 90
CORNERS = {"x1": 0.1, "y1": 0.1, "x2": 0.9, "y2": 0.9}
PHONE_NAME = "IMG_20250115_103212.jpg"

SAM_BACKUPS = (
    # (the moment of the backup, bank rows in sam's books by then)
    ("2026-09-14T19:05:00+00:00", 2),
    ("2026-10-12T18:40:00+00:00", 3),
)
# Money out is a positive amount with "debit", as in the scenarios' rows.
SAM_ROWS = (
    (
        "02-09-2026,NL11 EXAM 0000 1111 22,18.40,debit,Boekhandel"
        " Letter,NL555,IC,pas 4,481.60"
    ),
    (
        "09-09-2026,NL11 EXAM 0000 1111 22,7.25,debit,Bakkerij"
        " Korst,NL556,IC,pas 4,474.35"
    ),
    (
        "03-10-2026,NL11 EXAM 0000 1111 22,52.00,debit,Tuincentrum"
        " Blad,NL557,IC,pas 4,422.35"
    ),
)


# ---------------------------------------------------------------------------
# setup
# ---------------------------------------------------------------------------
def _photo_as_taken(*, receipt_jpg: Path) -> Any:
    """The receipt on a table, photographed with the phone held sideways."""
    from PIL import Image, ImageDraw

    with Image.open(receipt_jpg) as rendered:
        receipt = rendered.convert("RGB").resize((600, 770), Image.LANCZOS)
    table = Image.new("RGB", (750, 960), (176, 141, 102))
    draw = ImageDraw.Draw(table)
    for y in range(0, 960, 120):  # the planks of the table
        draw.line([(0, y), (750, y)], fill=(150, 117, 82), width=3)
    table.paste(receipt, (75, 95))
    return table.rotate(ANGLE, expand=True)


def _as_the_labeller_saves(*, raw: Path, rotated: Path, cropped: Path) -> None:
    """Rotate and crop ``raw`` with the calls the labeller makes."""
    from PIL import Image

    with Image.open(raw) as picture:
        picture.rotate(-ANGLE, expand=True).save(rotated)
    with Image.open(rotated) as picture:
        width, height = picture.size
        picture.crop(
            (
                int(CORNERS["x1"] * width),
                int(CORNERS["y1"] * height),
                int(CORNERS["x2"] * width),
                int(CORNERS["y2"] * height),
            )
        ).save(cropped)


def _make_photos(ctx: Any, config: dict[str, Any]) -> Path:
    """The photo trio and its metadata; returns the photo as taken."""
    dir_paths = config["dir_paths"]
    names = config["file_names"]["receipt_img"]
    input_dir = ctx.root / dir_paths["receipt_images_input_dir"]
    processed = ctx.root / dir_paths["receipt_images_processed_dir"]
    raw = input_dir / f"{PHOTO_STEM}.jpg"
    rotated = processed / f"{PHOTO_STEM}{names['rotate']}{names['rotate_ext']}"
    cropped = processed / f"{PHOTO_STEM}{names['crop']}{names['crop_ext']}"

    _photo_as_taken(receipt_jpg=raw).save(raw, "JPEG", quality=90)
    _as_the_labeller_saves(raw=raw, rotated=rotated, cropped=cropped)
    metadata = {
        "operations": [
            {"type": "rotate", "applied": True, "angle_degrees": ANGLE},
            {"type": "crop", "applied": True, "coordinates": CORNERS},
        ],
        "original_path": str(raw),
        "rotated_path": str(rotated),
        "cropped_path": str(cropped),
    }
    (processed / f"{PHOTO_STEM}{names['processing_metadata_ext']}").write_text(
        json.dumps(metadata, indent=2)
    )
    return raw


def _git(*arguments: str, cwd: Path, env: dict[str, str]) -> None:
    subprocess.run(  # nosec B603 B607
        ["git", *arguments],
        cwd=str(cwd),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def _sam_backs_up(ctx: Any, *, online: Path, env: dict[str, str]) -> None:
    """Another person's snapshots, made by the real backup code of other
    invented books on "their" computer, and pushed."""
    theirs = ctx.base / "sams-computer"
    books = theirs / "finance"
    clone = theirs / "finance-backups"
    books.mkdir(parents=True)
    _git("init", "-q", "-b", "main", str(clone), cwd=theirs, env=env)
    _git("remote", "add", "origin", str(online), cwd=clone, env=env)
    (books / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "dir_paths": {
                    "root_finance_path": str(books),
                    "working_subdir": "working_dir",
                    "hledger_plot_dir": "hledger_plots",
                },
                "backup": {"repo": str(clone), "user": OTHER_USER},
            }
        )
    )
    (books / "categories.yaml").write_text(
        "books: {}\nfood:\n  bakery: {}\ngarden: {}\n"
    )
    script = (
        "import sys\n"
        "from argparse import Namespace\n"
        "from datetime import datetime\n"
        "from hledger_preprocessor.backup import commands\n"
        "sys.exit(commands.run_backup(args=Namespace(config=sys.argv[1],"
        " backup=True, backup_repo=None, backup_user=None, push=True),"
        " now=datetime.fromisoformat(sys.argv[2])))\n"
    )
    for moment, rows in SAM_BACKUPS:
        (books / "examplebank_2026.csv").write_text(
            "\n".join(SAM_ROWS[:rows]) + "\n"
        )
        done = subprocess.run(  # nosec B603
            [sys.executable, "-c", script, str(books / "config.yaml"), moment],
            cwd=str(books),
            env={**env, "HLEDGER_BACKUP_PASSPHRASE": OTHER_PASSPHRASE},
            capture_output=True,
            text=True,
        )
        if done.returncode != 0:
            raise RuntimeError(
                f"the other person's backup failed:\n{done.stdout}{done.stderr}"
            )
    shutil.rmtree(theirs)


def _fill_the_phone(ctx: Any, *, raw: Path) -> None:
    """The phone: the receipt photo under the phone's own name, between
    other pictures and a video (none of them a receipt)."""
    from PIL import Image

    camera = ctx.home / "phone" / "DCIM" / "Camera"
    camera.mkdir(parents=True)
    shutil.copyfile(raw, camera / PHONE_NAME)
    wanted_size = raw.stat().st_size
    for name, size, colour in (
        ("IMG_20250111_174455.jpg", (640, 480), (231, 142, 84)),
        ("IMG_20250119_121530.jpg", (480, 640), (96, 150, 190)),
    ):
        picture = Image.new("RGB", size, colour)
        for x in range(0, size[0], 16):
            for y in range(0, size[1], 12):
                picture.putpixel((x, y), ((x * 3) % 256, (y * 5) % 256, 90))
        picture.save(camera / name, "JPEG", quality=85)
        assert (camera / name).stat().st_size != wanted_size  # nosec B101
    (camera / "VID_20250117_203011.mp4").write_bytes(
        b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 180
    )


def setup(ctx: Any) -> None:
    from scenarios.harness.session import session_env

    env = session_env(ctx)
    config = yaml.safe_load(ctx.config.read_text())
    raw = _make_photos(ctx, config)

    # The private repository both people push to, with sam's snapshots.
    online = ctx.base / "online" / "finance-backups.git"
    online.parent.mkdir()
    _git(
        "init", "-q", "--bare", "-b", "main", str(online), cwd=ctx.base, env=env
    )
    _sam_backs_up(ctx, online=online, env=env)

    # This laptop's clone, named in the config as the manual shows it.
    _git(
        "clone",
        "-q",
        str(online),
        str(ctx.home / "finance-backups"),
        cwd=ctx.base,
        env=env,
    )
    config["backup"] = {"repo": "~/finance-backups", "user": USER}
    ctx.config.write_text(yaml.safe_dump(config))

    _fill_the_phone(ctx, raw=raw)
    # What the photos were before the laptop was lost: `collect` compares
    # the photos that come back with these.
    photos = {
        str(path.relative_to(ctx.root)): (
            hashlib.sha256(path.read_bytes()).hexdigest()
        )
        for path in sorted(ctx.root.rglob("*.jpg"))
    }
    (ctx.base / "photos_before.json").write_text(json.dumps(photos, indent=2))


# ---------------------------------------------------------------------------
# collect
# ---------------------------------------------------------------------------
def _number(*, pattern: str, text: str) -> int:
    match = re.search(pattern, text)
    if match is None:
        raise ValueError(f"{pattern!r} is not in the step's output:\n{text}")
    return int(match.group(1))


def _reported(ctx: Any) -> dict[str, Any]:
    """The numbers the program printed, step by step."""
    steps = {
        step["id"]: " ".join(str(step.get("output", "")).split())
        for step in json.loads((ctx.base / "steps.json").read_text())
    }
    backup, restore, relink = steps["backup"], steps["restore"], steps["relink"]
    return {
        "snapshot_files": _number(pattern=r"(\d+) files \(", text=backup),
        "photos_listed": _number(
            pattern=r"(\d+) photos are listed", text=backup
        ),
        "originals_listed": _number(pattern=r"(\d+) original,", text=backup),
        "pushed": "Pushed." in backup,
        "restored_files": _number(
            pattern=r"Restored (\d+) files", text=restore
        ),
        "placeholders_after_restore": _number(
            pattern=r"(\d+) photos are placeholders", text=restore
        ),
        "phone_files_looked_at": _number(
            pattern=r"Looked at (\d+) files", text=relink
        ),
        "phone_files_read": _number(pattern=r"\(read (\d+) of", text=relink),
        "photos_found_by_hash": _number(
            pattern=r"Put back (\d+) photos", text=relink
        ),
        "photos_made_again": _number(pattern=r"Made (\d+) again", text=relink),
        "made_again_same_bytes": _number(
            pattern=r"(\d+) have the same bytes", text=relink
        ),
        "every_photo_back": "Every photo is back." in relink,
    }


def collect(ctx: Any) -> dict[str, Any]:
    from hledger_core.image_placeholder import is_placeholder

    from hledger_preprocessor.backup import repository

    facts = _reported(ctx)

    # The repository as it was cloned again on the new laptop.
    repo = str(ctx.home / "finance-backups")
    users = repository.list_users(repo=repo)
    facts["users"] = len(users)
    facts["user"] = USER
    facts["other_user"] = OTHER_USER
    for user in users:
        facts[f"snapshots_{user}"] = len(
            repository.list_snapshots(repo=repo, user=user)
        )
    facts["snapshots"] = sum(facts[f"snapshots_{user}"] for user in users)
    facts["readable_names_in_repository"] = sorted(
        name for name in os.listdir(repo) if not name.startswith(".")
    )

    # The restored books at the end.
    before = json.loads((ctx.base / "photos_before.json").read_text())
    facts["photos_before"] = len(before)
    facts["placeholders_at_the_end"] = sum(
        is_placeholder(path=str(ctx.root / rel)) for rel in before
    )
    facts["photos_back_same_bytes"] = sum(
        (ctx.root / rel).is_file()
        and hashlib.sha256((ctx.root / rel).read_bytes()).hexdigest() == digest
        for rel, digest in before.items()
    )
    labels = sorted((ctx.root / "receipt_labels").glob("*/*.json"))
    facts["labels_restored"] = len(labels)
    journals = sorted(ctx.root.rglob("all-years.journal"))
    facts["journal_made_from_restored_books"] = bool(journals)
    return facts
