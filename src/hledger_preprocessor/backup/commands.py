"""The four backup commands of ``hledger_preprocessor``: ``--backup``,
``--list-backups``, ``--restore`` and ``--relink-images``.

Each ``run_*`` returns the exit status and prints what it did.  Nothing
here prints file contents, and the passphrase is never printed, logged or
written to disk.
"""

from __future__ import annotations

import getpass
import os
import sys
from argparse import Namespace
from datetime import datetime, timezone
from typing import Any, Callable

from typeguard import typechecked

from hledger_preprocessor.backup import repository
from hledger_preprocessor.backup.cipher import AgePassphraseCipher
from hledger_preprocessor.backup.errors import BackupError, WrongPassphrase
from hledger_preprocessor.backup.layout import (
    CROPPED,
    KINDS,
    ORIGINAL,
    ROTATED,
    BackupSettings,
    RootLayout,
    load_layout,
)
from hledger_preprocessor.backup.rebuild import rebuild_processed
from hledger_preprocessor.backup.relink import count_placeholders, relink
from hledger_preprocessor.backup.snapshot import (
    build_archive,
    build_manifest,
    collect,
    read_manifest,
    restore,
)

# For scripts and tests; a person is asked at the terminal.
PASSPHRASE_ENV = "HLEDGER_BACKUP_PASSPHRASE"  # nosec B105
MIN_PASSPHRASE_CHARS = 16
# GitHub warns about files over 50 MB and refuses files over 100 MB.
LARGE_SNAPSHOT_BYTES = 50 * 1024 * 1024

NEW_PASSPHRASE_ANSWER = "new passphrase"  # nosec B105


@typechecked
def _megabytes(*, size: int) -> str:
    return f"{size / (1024 * 1024):.1f} MB"


@typechecked
def _when(*, moment: datetime) -> str:
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


@typechecked
def _prompt(*, text: str) -> str:
    try:
        return getpass.getpass(text)
    except (EOFError, KeyboardInterrupt) as error:
        raise BackupError("No passphrase given.") from error


@typechecked
def _check_new_passphrase(*, passphrase: str) -> None:
    if len(passphrase) < MIN_PASSPHRASE_CHARS:
        raise BackupError(
            f"The passphrase has {len(passphrase)} characters; a backup"
            f" needs at least {MIN_PASSPHRASE_CHARS}. Whoever gets hold of"
            " the repository can try passphrases for as long as they like,"
            " so its length is all that protects your data: take five or"
            " six unrelated words."
        )


@typechecked
def _ask_new_passphrase(*, user: str) -> str:
    """The passphrase of a user's first snapshot: typed twice."""
    from_env = os.environ.get(PASSPHRASE_ENV)
    if from_env is not None:
        _check_new_passphrase(passphrase=from_env)
        return from_env
    print(
        f"This is the first backup of user {user!r}. Choose its passphrase"
        " (five or six unrelated words). It is the only key: if you forget"
        " it, nobody can open your backups."
    )
    first = _prompt(text="New backup passphrase: ")
    _check_new_passphrase(passphrase=first)
    if _prompt(text="The same passphrase again: ") != first:
        raise BackupError("The two passphrases differ; nothing was written.")
    return first


@typechecked
def _ask_passphrase(*, user: str) -> str:
    from_env = os.environ.get(PASSPHRASE_ENV)
    if from_env is not None:
        return from_env
    return _prompt(text=f"Backup passphrase of {user!r}: ")


@typechecked
def _resolve_repo_and_user(
    *, args: Namespace, settings: BackupSettings, need_user: bool
) -> tuple[str, str | None]:
    repo_value = getattr(args, "backup_repo", None) or settings.repo
    if not repo_value:
        raise BackupError(
            "Which backup repository? Give --backup-repo <folder>, or put"
            " it in config.yaml:\n  backup:\n    repo: ~/finance-backups\n"
            "    user: <your name>"
        )
    repo = repository.check_repo(repo=repo_value)
    user = getattr(args, "backup_user", None) or settings.user
    if user is None and need_user:
        users = repository.list_users(repo=repo)
        if len(users) == 1:
            user = users[0]
        else:
            known = ", ".join(users) or "none yet"
            raise BackupError(
                "Which backup user? Give --backup-user <name> (users in"
                f" {repo}: {known})."
            )
    if user is not None:
        repository.check_user(user=user)
    return repo, user


@typechecked
def _settings_of(
    *, args: Namespace
) -> tuple[RootLayout | None, BackupSettings]:
    """The layout and backup settings of --config, when one is given."""
    if getattr(args, "config", None):
        layout, settings = load_layout(config_path=args.config)
        return layout, settings
    return None, BackupSettings()


@typechecked
def _refuse_overlap(*, layout: RootLayout, repo: str) -> None:
    """The repository inside the finance root would back itself up; the
    finance root inside the repository would sit, unencrypted, in a folder
    that is pushed."""
    root = os.path.realpath(layout.root)
    real_repo = os.path.realpath(repo)
    if os.path.commonpath([root, real_repo]) in (root, real_repo):
        raise BackupError(
            f"The backup repository ({repo}) and the finance root"
            f" ({layout.root}) must be two separate folders, not one inside"
            " the other."
        )


@typechecked
def _print_contents(*, manifest: dict[str, Any]) -> None:
    files = manifest["files"]
    images = manifest["images"]
    per_kind = {kind: 0 for kind in KINDS}
    for image in images:
        per_kind[image["kind"]] += 1
    size = sum(entry["size"] for entry in files)
    print(f"  {len(files)} files ({_megabytes(size=size)}) go in.")
    print(
        f"  {len(images)} photos are listed with their SHA-256, not copied:"
        f" {per_kind[ORIGINAL]} original, {per_kind[ROTATED]} rotated,"
        f" {per_kind[CROPPED]} cropped, {per_kind['other']} other."
    )
    for entry in manifest["left_out"]:
        print(f"  left out: {entry['path']} ({entry['reason']})")


@typechecked
def run_backup(
    *,
    args: Namespace,
    cipher: Any = None,
    now: datetime | None = None,
    ask: Callable[[str], str] = input,
) -> int:
    """``--backup``: write a new encrypted snapshot of the finance root."""
    cipher = cipher or AgePassphraseCipher()
    if not getattr(args, "config", None):
        raise BackupError("--backup needs --config <your config.yaml>.")
    layout, settings = load_layout(config_path=args.config)
    repo, user = _resolve_repo_and_user(
        args=args, settings=settings, need_user=True
    )
    assert user is not None  # nosec B101
    _refuse_overlap(layout=layout, repo=repo)

    print(f"Backing up {layout.root} as user {user!r} ...")
    # The passphrase first: a typo shows before the photos are hashed.
    latest_manifest: dict[str, Any] | None = None
    earlier = repository.list_snapshots(repo=repo, user=user)
    if earlier:
        latest = earlier[-1]
        passphrase = _ask_passphrase(user=user)
        with open(latest.path, "rb") as file:
            encrypted_latest = file.read()
        try:
            latest_manifest = read_manifest(
                archive=cipher.decrypt(
                    data=encrypted_latest, passphrase=passphrase
                )
            )
        except WrongPassphrase:
            # A typo here would make a snapshot nobody can open.
            if os.environ.get(PASSPHRASE_ENV) is not None:
                raise BackupError(
                    "This passphrase does not open your latest backup"
                    f" ({latest.version}); nothing was written."
                ) from None
            answer = ask(
                "This passphrase does not open your latest backup"
                f" ({latest.version}). A typo? Press Enter to stop. To use"
                " it as your NEW passphrase from now on (older backups"
                f" keep the old one), type: {NEW_PASSPHRASE_ANSWER}\n> "
            )
            if answer.strip().lower() != NEW_PASSPHRASE_ANSWER:
                raise BackupError("Nothing was written.") from None
            _check_new_passphrase(passphrase=passphrase)
            if _prompt(text="The new passphrase again: ") != passphrase:
                raise BackupError(
                    "The two passphrases differ; nothing was written."
                ) from None
    else:
        passphrase = _ask_new_passphrase(user=user)

    found = collect(layout=layout)
    moment = now or datetime.now(timezone.utc)
    version = repository.new_version(now=moment)
    manifest = build_manifest(
        layout=layout, found=found, user=user, version=version, created=moment
    )
    _print_contents(manifest=manifest)
    if (
        latest_manifest is not None
        and latest_manifest["content_sha256"] == manifest["content_sha256"]
    ):
        print(
            "Nothing changed since your latest backup"
            f" ({latest.version}, {_when(moment=latest.created)});"
            " no new snapshot is needed."
        )
        _push_if_asked(args=args, repo=repo)
        return 0

    archive = build_archive(found=found, manifest=manifest)
    encrypted = cipher.encrypt(data=archive, passphrase=passphrase)
    path = repository.write_snapshot(
        repo=repo, user=user, version=version, data=encrypted
    )
    # A backup that cannot be read back is worse than none: open the file
    # that was written, with the passphrase that was typed.
    with open(path, "rb") as file:
        if cipher.decrypt(data=file.read(), passphrase=passphrase) != archive:
            os.unlink(path)
            raise BackupError(
                "The snapshot did not read back as it was written; it was"
                " removed. Run the backup again."
            )
    print(
        f"Snapshot {version} written and read back:"
        f" {path} ({_megabytes(size=len(encrypted))})."
    )
    if len(encrypted) > LARGE_SNAPSHOT_BYTES:
        print(
            "  Warning: GitHub refuses files over 100 MB. See 'left out'"
            " above and backup: exclude: in config.yaml."
        )

    readme = repository.ensure_readme(repo=repo)
    if not repository.is_git_repo(repo=repo):
        print(
            f"  {repo} is not a git repository: the snapshot is only in"
            " that folder."
        )
        return 0
    repository.commit(
        repo=repo,
        paths=[path] + ([readme] if readme else []),
        message=f"backup: {user} {version}",
    )
    print("  Committed.")
    if not _push_if_asked(args=args, repo=repo):
        print(
            "  NOT pushed: the snapshot is only on this computer until you"
            f" run 'git -C {repo} push' (or --backup --push)."
        )
    return 0


@typechecked
def _push_if_asked(*, args: Namespace, repo: str) -> bool:
    if not getattr(args, "push", False):
        return False
    if not repository.is_git_repo(repo=repo):
        raise BackupError(f"--push: {repo} is not a git repository.")
    repository.push(repo=repo)
    print("  Pushed.")
    return True


@typechecked
def run_list_backups(*, args: Namespace) -> int:
    """``--list-backups``: the users and their snapshots (no passphrase:
    names, times and sizes are all anyone can see without it)."""
    _layout, settings = _settings_of(args=args)
    repo, only_user = _resolve_repo_and_user(
        args=args, settings=settings, need_user=False
    )
    users = [only_user] if only_user else repository.list_users(repo=repo)
    if not users:
        print(f"There are no backups in {repo}.")
        return 0
    for user in users:
        snapshots = repository.list_snapshots(repo=repo, user=user)
        print(f"{user}: {len(snapshots)} snapshot(s)")
        for snapshot in snapshots:
            newest = "  <- newest" if snapshot is snapshots[-1] else ""
            print(
                f"  {snapshot.version}  {_when(moment=snapshot.created)}"
                f"  {_megabytes(size=snapshot.size):>9}{newest}"
            )
    return 0


@typechecked
def run_restore(*, args: Namespace, cipher: Any = None) -> int:
    """``--restore``: put a snapshot back as a finance root."""
    cipher = cipher or AgePassphraseCipher()
    # No --config needed (the config is in the snapshot); when one is
    # given only its backup: section is used.
    settings = BackupSettings()
    if getattr(args, "config", None) and os.path.isfile(args.config):
        _layout, settings = load_layout(config_path=args.config)
    repo, user = _resolve_repo_and_user(
        args=args, settings=settings, need_user=True
    )
    assert user is not None  # nosec B101
    snapshot = repository.find_snapshot(
        repo=repo, user=user, version=getattr(args, "backup_version", None)
    )
    print(
        f"Restoring snapshot {snapshot.version} of user {user!r}"
        f" ({_when(moment=snapshot.created)},"
        f" {_megabytes(size=snapshot.size)}) ..."
    )
    with open(snapshot.path, "rb") as file:
        encrypted = file.read()
    archive = cipher.decrypt(
        data=encrypted, passphrase=_ask_passphrase(user=user)
    )
    manifest = read_manifest(archive=archive)
    # Somebody with write access to the repository cannot make an old
    # snapshot pass for a newer one, or one user's for another's.
    if manifest["version"] != snapshot.version or manifest["user"] != user:
        raise BackupError(
            f"{snapshot.path} holds snapshot {manifest['version']} of user"
            f" {manifest['user']!r}, not what its name says. The repository"
            " was tampered with or files were renamed; nothing was restored."
        )
    target = getattr(args, "restore_to", None) or manifest["root"]
    report = restore(archive=archive, target=target)

    placeholders = sum(report.placeholders.values())
    print(f"Restored {report.files} files into {report.target}.")
    if report.rebased_files:
        print(
            f"  The backup was of {report.old_root}: that folder name was"
            f" rewritten in {report.rebased_files} file(s)."
        )
    if not report.config_root_ok:
        print(
            f"  Warning: set dir_paths: root_finance_path: {report.target}"
            f" in {report.config_path} yourself."
        )
    for entry in manifest["left_out"]:
        print(f"  not in the backup: {entry['path']} ({entry['reason']})")
    if placeholders:
        print(
            f"  {placeholders} photos are placeholders for now"
            f" ({report.placeholders[ORIGINAL]} original,"
            f" {report.placeholders[ROTATED]} rotated,"
            f" {report.placeholders[CROPPED]} cropped,"
            f" {report.placeholders['other']} other). Put them back with:"
        )
        print(
            f"    hledger_preprocessor --config {report.config_path}"
            " --relink-images <folder with photos> [<more folders> ...]"
        )
    return 0


@typechecked
def run_relink_images(*, args: Namespace) -> int:
    """``--relink-images``: find the photos of the placeholders again."""
    if not getattr(args, "config", None):
        raise BackupError("--relink-images needs --config <your config.yaml>.")
    layout, _settings = load_layout(config_path=args.config)
    before = count_placeholders(layout=layout)
    if not sum(before.values()):
        print(f"No photo in {layout.root} is a placeholder; nothing to do.")
        return 0
    print(
        f"Looking for {sum(before.values())} photos in"
        f" {', '.join(args.relink_images)} ..."
    )
    report = relink(layout=layout, sources=list(args.relink_images))
    print(
        f"Looked at {report.files_looked_at} files (read"
        f" {report.files_hashed} of a size that could match)."
    )
    print(
        f"Put back {report.total_restored} photos found by their SHA-256:"
        f" {report.restored[ORIGINAL]} original,"
        f" {report.restored[ROTATED]} rotated,"
        f" {report.restored[CROPPED]} cropped,"
        f" {report.restored['other']} other."
    )

    # A phone has the originals only: the rotated and cropped versions
    # are made again, the way the backup says they were made.
    if report.still_missing[ROTATED] or report.still_missing[CROPPED]:
        print(
            "Making rotated and cropped photos again from the originals"
            " (about half a second each) ..."
        )
        rebuilt = rebuild_processed(layout=layout)
        same = sum(rebuilt.identical.values())
        print(
            f"Made {rebuilt.total} again"
            f" ({rebuilt.identical[ROTATED] + rebuilt.remade[ROTATED]}"
            " rotated,"
            f" {rebuilt.identical[CROPPED] + rebuilt.remade[CROPPED]}"
            f" cropped): {same} have the same bytes as before"
            + (
                f", {rebuilt.total - same} are the same picture in other"
                " bytes (another Pillow version)."
                if rebuilt.total - same
                else "."
            )
        )
        if rebuilt.failed:
            print(
                f"  {rebuilt.failed} could not be made again (unreadable"
                " photo or metadata)."
            )

    after = count_placeholders(layout=layout)
    if sum(after.values()):
        print(
            f"Still placeholders: {sum(after.values())}"
            f" ({after[ORIGINAL]} original, {after[ROTATED]} rotated,"
            f" {after[CROPPED]} cropped, {after['other']} other). Run again"
            " with other folders; a photo that was edited or re-saved has"
            " other bytes and is not recognised."
        )
    else:
        print("Every photo is back.")
    return 0


@typechecked
def run(*, args: Namespace) -> int | None:
    """Run the backup command ``args`` asks for; None if it asks for none."""
    commands = (
        ("backup", run_backup),
        ("list_backups", run_list_backups),
        ("restore", run_restore),
        ("relink_images", run_relink_images),
    )
    asked = [
        (name, command)
        for name, command in commands
        if getattr(args, name, None)
    ]
    if not asked:
        return None
    try:
        if len(asked) > 1:
            raise BackupError(
                "One at a time: --backup, --list-backups, --restore or"
                " --relink-images."
            )
        return asked[0][1](args=args)
    except BackupError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
