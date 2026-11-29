"""What can go wrong in a backup, said in words for the user."""


class BackupError(Exception):
    """A backup, restore or relink cannot go on; the message says why."""


class WrongPassphrase(BackupError):
    """The passphrase does not open the snapshot."""
