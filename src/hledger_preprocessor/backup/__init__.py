"""Encrypted backups of a finance root, for several users in one repository.

``--backup`` packs what cannot be made again (config, categories, rules,
tags, bank CSVs, receipt labels, photo metadata) into one tar.gz, encrypts
it with a passphrase in the age format and writes it to
``<repository>/users/<user>/<version>.tar.gz.age``.  Photos are too big:
the snapshot lists each one with its SHA-256.  ``--restore`` puts the files
back and a placeholder where every photo was; ``--relink-images`` finds the
photos again, whatever their names, by that SHA-256.

Requirements: ``requirements.md`` (BK-*) in the repository root.
"""
