# hledger-preprocessor requirements

Requirements of what hledger-preprocessor does itself. The terminal
screens are in `tui-image-labeller/requirements.md` (TB-\*), the AI
suggestions in `hledger-ai/ai_strategy_requirements.md`.

IDs are stable: never renumber, and retire an ID instead of reusing it.
*(design choice)* marks a decision made while building, not asked for; it
may change.

## Backup and restore (BK)

`hledger_preprocessor --backup | --list-backups | --restore | --relink-images`: encrypted snapshots of a finance root in a repository
that several users share. Code: `hledger_preprocessor.backup`
(`commands`, `snapshot`, `repository`, `cipher`, `relink`, `rebuild`,
`photos`, `layout`); placeholder photos: `hledger_core.image_placeholder`.
Manual: section J.

Asked for by the user on 2026-11-28 (their text is the section "Backup
request" below); the requirements here follow it.

### The use case

- **BK-1** The laptop is gone. Months later, on a new one, the user
  clones the backup repository, types one passphrase they remember, gets
  the newest snapshot back as their finance root, adds the bank's new CSV
  and works on from where they were.
- **BK-2** The receipt photos are not in the backup (too big). They come
  back later, from a phone or another disk, under whatever names; until
  then the finance root works without them (BK-33).
- **BK-3** One repository holds the backups of several users, each with
  their own versions.

### What is in a snapshot

- **BK-4** Everything in the finance root that cannot be made again: the
  config, `categories.yaml`, `categorisation_rules.yaml` (the rules that
  used to be `private_logic.py`), `tags.yaml` (tags and events),
  `traceability.yaml`, `transaction_tags.yaml`, the bank CSVs, the opening
  journals, the receipt labels, and per photo how it was rotated and
  cropped and which photos are one receipt.
- **BK-5** *(design choice)* Not a list of names: every file in the
  finance root goes in, except what BK-6 leaves out. A kind of file added
  to the root later is in the next backup without a change here.
- **BK-6** Left out: the working folder and the plot folder (the pipeline
  makes them again) *(design choice)*; photos (BK-7); `.git` folders and
  symbolic links; a file over 20 MB (`backup: max_file_mb:`); what
  `backup: exclude:` in `config.yaml` names (patterns on the path inside
  the root; `*` also crosses folders).
- **BK-7** A photo is listed, not copied: its path, size, SHA-256 and
  whether it is an original, a rotated or a cropped photo.
- **BK-8** The config is in the snapshot also when it is kept outside the
  finance root.
- **BK-9** Every backup prints how many files go in, how many photos are
  listed, and each thing it left out with the reason; the snapshot's
  `manifest.json` records the same.
- **BK-10** *(design choice)* Not in a snapshot: the trained AI models and
  their caches (`~/.hledger-ai`; `--train` makes them again) and anything
  outside the finance root.
- **BK-46** *(design choice)* Each file is read once: the bytes that are
  hashed are the bytes in the snapshot. A program that is still open and
  saves a file during the backup (a TUI that saves at every key) does no
  harm.

### Encryption

- **BK-11** A standard format, not one of our own: a snapshot is a tar.gz
  encrypted as an [age](https://age-encryption.org/v1) file with a
  passphrase. Any age program opens it without hledger-preprocessor:
  `age --decrypt <snapshot> | tar -xz`.
- **BK-12** Resistant to quantum computers: only symmetric cryptography
  (scrypt makes the key from the passphrase, ChaCha20-Poly1305 encrypts).
  There is no public-key step for Shor's algorithm to break.
- **BK-13** One passphrase per user is the only secret. There is no key
  file to keep or lose, and no way to reset the passphrase.
- **BK-14** If the repository leaks, a snapshot shows only the user's
  name, when it was made and how big it is. No file name, amount, shop or
  photo name is readable.
- **BK-15** *(design choice)* A first passphrase has at least 16
  characters and is typed twice: whoever has the repository can try
  passphrases for as long as they like, so its length is what protects
  the data.
- **BK-16** A typo cannot make a snapshot nobody can open: the passphrase
  must open the user's latest snapshot, else nothing is written. Changing
  the passphrase takes typing the words `new passphrase` when asked.
  *(design choice)*
- **BK-17** A new snapshot is read back from disk and decrypted before
  the backup says it is done. *(design choice)*
- **BK-18** The passphrase is asked at the terminal and is never printed,
  logged or stored. `HLEDGER_BACKUP_PASSPHRASE` gives it to scripts and
  tests.
- **BK-19** A snapshot somebody changed is refused, not half restored:
  the encryption authenticates it, every file is checked against the
  SHA-256 in the manifest, a path that leaves the finance root is refused,
  and a snapshot renamed to pass for a newer one, or for another user's,
  is refused (the manifest names user and version).

### Repository, users and versions

- **BK-20** A snapshot is the file `users/<user>/<version>.tar.gz.age` in
  the backup repository: a clone of a private git repository, or any
  folder.
- **BK-21** Each user has their own passphrase. One user cannot read
  another's snapshots.
- **BK-22** `<version>` is the UTC time of the backup
  (`20310304T100000Z`). The newest is the last by name; older versions
  stay, and a snapshot is never changed after it is written.
- **BK-23** When nothing in the backup changed since the user's latest
  snapshot, no new one is written. *(design choice)*
- **BK-24** `--backup` commits the snapshot, and nothing else that is
  changed in the repository. `--push` also pushes; without it the backup
  says the snapshot is not pushed yet. *(design choice: pushing is asked
  for)*
- **BK-25** Two users pushing to the same repository never conflict: a
  push first fetches the others' snapshots.
- **BK-26** `--list-backups` shows the users and each one's versions with
  time and size, without a passphrase.
- **BK-27** The backup repository and the finance root are two separate
  folders; one inside the other is refused (the repository would back
  itself up, or the unencrypted root would sit in a folder that is
  pushed).
- **BK-28** A user name is 1 to 32 lower-case letters, digits, `-` or
  `_`. Everybody with access to the repository can read it.
- **BK-29** The first backup puts a `README.md` in the repository that
  says how to restore, also by hand. *(design choice)*
- **BK-30** Repository and user come from `--backup-repo` and
  `--backup-user`, else from `backup: repo:` and `backup: user:` in
  `config.yaml`; a repository with one user needs no user name.

### Restore

- **BK-31** `--restore` needs no config (it is in the snapshot). It
  restores the newest version, or the one `--backup-version` names.
- **BK-32** It restores into the folder the backup was made of, or into
  `--restore-to`. That folder must be empty or not exist: a restore never
  writes over files. It is all or nothing: on an error no folder is left
  behind.
- **BK-33** The restored root works as it is: the config loads, the
  labelled receipts are found, the pipeline runs. Empty folders the
  program expects come back too.
- **BK-34** Restored into another folder (another user name, another
  disk), the old folder's path is rewritten in the config, the labels,
  the photo metadata and the grouping (`.json`, `.yaml`, `.yml`). The
  bank's CSVs are never changed. *(design choice)*
- **BK-35** *(design choice)* The restored folder is readable by its
  owner only.

### Photos

- **BK-36** Where a photo was, a restore puts a placeholder: a small JPEG
  that every image reader opens and that reads "Photo not restored yet".
  A comment inside it names the SHA-256 and size of the photo it stands
  for, so two placeholders never have the same bytes.
- **BK-37** A receipt that has its label needs no photo: it is found by
  the photo's path, whichever of the two keys its label uses.
- **BK-38** A receipt without a label waits: while its photo, or the
  rotated or cropped version of it, is a placeholder, it is left out of
  rotating, cropping, grouping and labelling, and the program says how
  many wait and how to get them back. *(design choice)*
- **BK-39** `--relink-images <folder> [<folder> ...]` searches folders of
  photos, through all subfolders and whatever the files are called, and
  puts every photo back where its label expects it, recognised by its
  SHA-256. Originals, rotated and cropped photos are found the same way.
- **BK-40** The searched folders are never changed. Only files of a size
  that a missing photo has are read, so a folder full of other photos and
  videos is gone through quickly.
- **BK-41** A phone holds the originals only. The rotated and cropped
  photos are made again from them, with the angle and corners the backup
  holds. The result says how many have the same bytes as before and how
  many are the same picture in other bytes (another Pillow version).
  *(design choice)*
- **BK-42** It says what is still a placeholder, per kind, and can be run
  again with other folders. A photo that was edited or saved again has
  other bytes and is not recognised.
- **BK-43** A backup made while some photos are still placeholders lists
  them as the photos they stand for: nothing is forgotten between a
  restore and the next backup.
- **BK-44** Putting photos back changes nothing in a snapshot, so it
  needs no new one.
- **BK-45** *(design choice)* A placeholder is not a photo to learn
  from: hledger-ai leaves placeholders out of training and of the
  suggestions it prepares, and `--train` says how many photos are still
  placeholders.

### Not built

- Recognising a photo that was saved again or resized (a perceptual
  hash).
- Removing old snapshots, or giving old snapshots a new passphrase.
- Backing up the trained AI models.

## Backup request

```text
Yes add the encrypt decrypt. Make sure it is standard and can be used for multiple users (I will create a separate private repo to which the encrypted data for multiple users may be pushed).

I assume the following data will be included:
config
private_logic
categories.yaml
<events tags followability> (wherever they are stored now).
input csv's.
the receipt label jsons
(Hence a list of the input receipt image files, not necessarily the images themselves as they are too big).
<something I may have forgotten>.

The usecase is:

I throw my laptop in the water, a few months later I get a new one, I want to download the new bank csv and download my private data from git, and I still remember my 1 manual password, I select the most recent version of the data, and then I can continue working from that position, (I will have to get all the images in there anew from my phone or another hdd backup or something), it should work with dummy placeholders of images (their hash should be stored in the backup so a program can automatically scan a scrambled folder and find the right images from either directoriees of original, rotated, and/or cropped images and link them again to the correct receipts).

I want to be able to support multiple users in that 1 repo, each with their own dataversions.
Add it to the right requirements.md file.
```
