"""The backup repository: one folder, usually a private git repository,
that holds the encrypted snapshots of several users.

    README.md                                how to restore by hand
    users/<user>/<version>.tar.gz.age        one snapshot

``<version>`` is the UTC time the snapshot was made (``20261128T201503Z``),
so the newest snapshot of a user is the last one by name.  Users never
write to each other's folder and no file is ever changed after it is
written, so two users pushing to the same repository cannot conflict.
"""

from __future__ import annotations

import os
import re
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone

from typeguard import typechecked

from hledger_preprocessor.backup.errors import BackupError

USERS_DIR = "users"
SNAPSHOT_SUFFIX = ".tar.gz.age"
README_NAME = "README.md"

_USER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_VERSION = re.compile(r"[0-9]{8}T[0-9]{6}Z")

README_TEXT = """# Encrypted finance backups

Each file `users/<user>/<version>.tar.gz.age` is one snapshot of that
user's finance root, made by `hledger_preprocessor --backup`.
`<version>` is the UTC time it was made; the last one by name is the
newest.

A snapshot is a tar.gz encrypted with the user's passphrase in the
[age](https://age-encryption.org) format (scrypt + ChaCha20-Poly1305).
Without the passphrase nobody can read it, with it anybody can: there is
no other key and no way to reset it.

## Restore

    hledger_preprocessor --restore --backup-repo <this folder> \\
        --backup-user <user> [--backup-version <version>] \\
        [--restore-to <folder>]

Then put the receipt photos back (the snapshot holds their SHA-256, not
the photos):

    hledger_preprocessor --config <folder>/config.yaml \\
        --relink-images <folder with photos> [<another folder> ...]

## Restore by hand

Any age implementation opens a snapshot, without hledger_preprocessor:

    age --decrypt users/<user>/<version>.tar.gz.age | tar -xz

That gives `manifest.json` (what the snapshot holds; `images` lists every
photo with its SHA-256) and `root/` (the files of the finance root).

## Do not add anything else

Only encrypted snapshots belong here. Never commit a decrypted snapshot.
"""


@dataclass(frozen=True)
class Snapshot:
    user: str
    version: str
    path: str
    size: int

    @property
    def created(self) -> datetime:
        return datetime.strptime(self.version, "%Y%m%dT%H%M%SZ").replace(
            tzinfo=timezone.utc
        )


@typechecked
def check_user(*, user: str) -> str:
    if not _USER.fullmatch(user):
        raise BackupError(
            f"{user!r} cannot be a backup user name: use 1 to 32 lower-case"
            " letters, digits, - or _ (it becomes a folder name that"
            " everybody with access to the repository can read)."
        )
    return user


@typechecked
def check_repo(*, repo: str) -> str:
    repo = os.path.abspath(os.path.expanduser(repo))
    if not os.path.isdir(repo):
        raise BackupError(
            f"The backup repository {repo} does not exist. Clone your"
            " private backup repository there (or make the folder) first."
        )
    return repo


@typechecked
def new_version(*, now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


@typechecked
def user_dir(*, repo: str, user: str) -> str:
    return os.path.join(repo, USERS_DIR, check_user(user=user))


@typechecked
def list_users(*, repo: str) -> list[str]:
    users_path = os.path.join(repo, USERS_DIR)
    if not os.path.isdir(users_path):
        return []
    return sorted(
        name
        for name in os.listdir(users_path)
        if _USER.fullmatch(name)
        and os.path.isdir(os.path.join(users_path, name))
    )


@typechecked
def list_snapshots(*, repo: str, user: str) -> list[Snapshot]:
    """The user's snapshots, oldest first."""
    folder = user_dir(repo=repo, user=user)
    if not os.path.isdir(folder):
        return []
    found: list[Snapshot] = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(SNAPSHOT_SUFFIX):
            continue
        version = name[: -len(SNAPSHOT_SUFFIX)]
        path = os.path.join(folder, name)
        if _VERSION.fullmatch(version) and os.path.isfile(path):
            found.append(
                Snapshot(
                    user=user,
                    version=version,
                    path=path,
                    size=os.path.getsize(path),
                )
            )
    return found


@typechecked
def find_snapshot(
    *, repo: str, user: str, version: str | None = None
) -> Snapshot:
    """The snapshot with this version, or the user's newest one."""
    snapshots = list_snapshots(repo=repo, user=user)
    if not snapshots:
        known = ", ".join(list_users(repo=repo)) or "none"
        raise BackupError(
            f"There is no backup of user {user!r} in {repo} (users with a"
            f" backup: {known})."
        )
    if version is None:
        return snapshots[-1]
    for snapshot in snapshots:
        if snapshot.version == version:
            return snapshot
    raise BackupError(
        f"User {user!r} has no backup with version {version!r}; see"
        " --list-backups."
    )


@typechecked
def write_snapshot(*, repo: str, user: str, version: str, data: bytes) -> str:
    """Write a new snapshot file; one that exists is never written over."""
    folder = user_dir(repo=repo, user=user)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, version + SNAPSHOT_SUFFIX)
    if os.path.lexists(path):
        raise BackupError(f"{path} exists already; wait a second and retry.")
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".writing-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, 0o644)
        os.rename(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
    return path


@typechecked
def ensure_readme(*, repo: str) -> str | None:
    """Write the README if the repository has none; returns its path if it
    was written."""
    path = os.path.join(repo, README_NAME)
    if os.path.lexists(path):
        return None
    with open(path, "w", encoding="utf-8") as file:
        file.write(README_TEXT)
    return path


# ----------------------------------------------------------------------
# git
# ----------------------------------------------------------------------


@typechecked
def _git(
    *, repo: str, arguments: list[str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603 B607
        ["git", "-C", repo, *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


@typechecked
def is_git_repo(*, repo: str) -> bool:
    """Whether ``repo`` is the top folder of a git working tree."""
    try:
        result = _git(repo=repo, arguments=["rev-parse", "--show-toplevel"])
    except FileNotFoundError:
        return False
    return result.returncode == 0 and os.path.realpath(
        result.stdout.strip()
    ) == os.path.realpath(repo)


@typechecked
def commit(*, repo: str, paths: list[str], message: str) -> None:
    """Commit only ``paths``, whatever else is changed in the repository."""
    relative = [os.path.relpath(path, repo) for path in paths]
    added = _git(repo=repo, arguments=["add", "--", *relative])
    if added.returncode != 0:
        raise BackupError(
            "The snapshot is written, but git add failed:\n"
            + added.stderr.strip()
        )
    done = _git(repo=repo, arguments=["commit", "-m", message, "--", *relative])
    if done.returncode != 0:
        raise BackupError(
            "The snapshot is written, but git commit failed:\n"
            + (done.stderr.strip() or done.stdout.strip())
        )


@typechecked
def _git_output(*, repo: str, arguments: list[str]) -> str | None:
    result = _git(repo=repo, arguments=arguments)
    return result.stdout.strip() if result.returncode == 0 else None


@typechecked
def push(*, repo: str) -> None:
    """Push the commits.  Another user may have pushed a snapshot in the
    meantime: snapshots never touch the same file, so putting this commit
    on top of theirs always works."""
    branch = _git_output(
        repo=repo, arguments=["symbolic-ref", "--quiet", "--short", "HEAD"]
    )
    if not branch:
        raise BackupError(
            "The snapshot is committed, but the backup repository is not on"
            " a branch; push it yourself."
        )
    remote = (
        _git_output(
            repo=repo, arguments=["config", "--get", f"branch.{branch}.remote"]
        )
        or "origin"
    )
    on_remote = _git(
        repo=repo,
        arguments=["ls-remote", "--exit-code", "--heads", remote, branch],
    )
    if on_remote.returncode == 0:
        pulled = _git(
            repo=repo,
            arguments=["pull", "--rebase", "--autostash", remote, branch],
        )
        if pulled.returncode != 0:
            raise BackupError(
                "The snapshot is committed, but fetching the others'"
                " snapshots before pushing failed:\n"
                + (pulled.stderr.strip() or pulled.stdout.strip())
            )
    elif on_remote.returncode != 2:  # 2: the remote has no such branch yet
        raise BackupError(
            f"The snapshot is committed, but the remote {remote!r} cannot be"
            f" reached:\n{on_remote.stderr.strip()}"
        )
    pushed = _git(
        repo=repo, arguments=["push", "--set-upstream", remote, branch]
    )
    if pushed.returncode != 0:
        raise BackupError(
            "The snapshot is committed, but git push failed:\n"
            + (pushed.stderr.strip() or pushed.stdout.strip())
        )
