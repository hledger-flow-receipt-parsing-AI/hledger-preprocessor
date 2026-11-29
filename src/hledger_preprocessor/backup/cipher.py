"""Passphrase encryption in the age format (https://age-encryption.org/v1).

A snapshot is an ordinary age file with one scrypt recipient: scrypt turns
the passphrase into the key, ChaCha20-Poly1305 encrypts and authenticates.
No public-key step is involved, so there is nothing for a quantum computer
to break with Shor's algorithm, and any age implementation opens the file:

    age --decrypt snapshot.tar.gz.age | tar -xz
"""

from __future__ import annotations

from typing import Any

from typeguard import typechecked

from hledger_preprocessor.backup.errors import BackupError, WrongPassphrase

AGE_HEADER = b"age-encryption.org/v1\n"


def _pyrage() -> Any:
    try:
        import pyrage
    except ImportError as error:
        raise BackupError(
            "Backups need the age library: pip install pyrage"
        ) from error
    return pyrage


class AgePassphraseCipher:
    """Encrypts and decrypts bytes with a passphrase, as age does."""

    @typechecked
    def encrypt(self, *, data: bytes, passphrase: str) -> bytes:
        return bytes(_pyrage().passphrase.encrypt(data, passphrase))

    @typechecked
    def decrypt(self, *, data: bytes, passphrase: str) -> bytes:
        pyrage = _pyrage()
        if not data.startswith(AGE_HEADER):
            raise BackupError("This is not an age-encrypted snapshot.")
        try:
            return bytes(pyrage.passphrase.decrypt(data, passphrase))
        except pyrage.DecryptError as error:
            raise WrongPassphrase(
                "The passphrase does not open this snapshot (or the"
                " snapshot is damaged)."
            ) from error
