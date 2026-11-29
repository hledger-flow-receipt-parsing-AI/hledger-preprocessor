# hledger-preprocessor Manual

## Overview

This project automates personal bookkeeping using plain-text accounting. It
combines:

- **hledger** — Haskell-based plain-text accounting tool
- **hledger-flow** — opinionated directory structure for hledger files (custom fork)
- **hledger_preprocessor** — Python pip package that preprocesses bank CSVs, receipt
  images, and asset data into hledger journals
- **hledger_plot** — Python pip package that visualises financial data

The workflow: you provide a `config.yaml`, bank CSV exports, and optionally
receipt images. `start.sh` orchestrates everything — preprocessing, hledger-flow
import, and plotting.

______________________________________________________________________

## A. Quick Start

### A.1 Install prerequisites

```sh
conda env create --file environment.yml
conda activate hledger_preprocessor
pip install -e .
sudo snap install yq          # YAML parser used by start.sh
sudo apt install hledger       # plain-text accounting CLI
```

Install the custom hledger-flow fork:

```sh
# Install Haskell stack
curl -sSL https://get.haskellstack.org/ | sh
sudo apt-get install libgmp-dev

# Clone and build the fork
git clone git@github.com:a-t-0/hledger-flow.git
cd hledger-flow
chmod +x bin/build-and-test
./bin/build-and-test

# Add to path (if not already)
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc

# Verify
hledger-flow --version
```

### A.2 Configure

Copy and edit the example config:

```sh
cp example_config.yaml ~/finance/config.yaml
```

The config has these sections:

- **account_configs** — one entry per bank account / asset wallet, specifying
  the CSV file, currency, account holder, bank name, account type, and column
  mapping
- **dir_paths** — all relative to `root_finance_path`: working directory,
  receipt directories, asset CSVs, plot output
- **file_names** — start journal, root journal, categories file, receipt image
  naming conventions
- **categorisation** — `quick: true/false` (unused); the rules live in `categorisation_rules.yaml` (section H)
- **csv_encoding** — e.g. `utf-8`
- **matching_algo** — controls how receipts are matched to bank transactions
  (date window, amount range, month/day swap)

### A.3 Run

```sh
./start.sh --config ~/finance/config.yaml
```

This will:

1. Parse the config and validate prerequisites
1. Activate the `hledger_preprocessor` conda environment
1. Clear and recreate the working directory
1. Run `hledger_preprocessor --preprocess-assets`
1. Run `hledger-flow import`
1. Generate balance reports and plots with `hledger_plot`

Add `--randomize` to anonymise amounts in the plots.

______________________________________________________________________

## B. hledger CLI Basics

### B.1 Creating a starter journal

```sh
mkdir -p ~/finance
cat > ~/finance/start_pos/2024_complete.journal << EOF
; Starting position journal
2024-01-01 Opening balances
    Assets:Bank:Checking     EUR 1000.00
    Equity:Opening Balances
EOF
```

Point `file_names.start_journal_filepath` in your config to this file
(relative to `root_finance_path`).

### B.2 Common hledger commands

```sh
# Balance in Euros (converts all currencies)
hledger bal -X EUR -f ~/finance/working_dir/all-years.journal

# Assets only
hledger bal -X EUR assets

# Monthly breakdown with averages and total
hledger balance -M -A -b 2024-05 -T -X EUR

# Forecast (if periodic transactions defined)
hledger balance -M -A -b 2024-05 --forecast -T -X EUR

# Exclude equity
hledger balance -M -A -b 2024-05 -T assets expenses liabilities -X EUR
```

### B.3 CLI flag reference

| Flag         | Meaning                                |
| ------------ | -------------------------------------- |
| `-X EUR`     | Convert all amounts to EUR             |
| `cur:EUR`    | Only include EUR transactions          |
| `balance`    | Show account balances                  |
| `-M`         | Monthly granularity                    |
| `-A`         | Show averages                          |
| `-b DATE`    | Begin from date                        |
| `-T`         | Show totals                            |
| `--forecast` | Include periodic transaction forecasts |

______________________________________________________________________

## C. hledger_preprocessor CLI

All actions require `--config <path>`:

```sh
hledger_preprocessor --config ~/finance/config.yaml <action>
```

### Actions

| Flag                              | Short | Description                                                          |
| --------------------------------- | ----- | -------------------------------------------------------------------- |
| `--new-setup`                     | `-n`  | Create directory structure for a new account                         |
| `--preprocess-csvs`               | `-o`  | Convert bank CSVs to hledger-flow format (requires `-p`)             |
| `--preprocess-assets`             | `-s`  | Preprocess exported asset CSVs                                       |
| `--generate-rules`                | `-r`  | Generate `.rules` file for hledger-flow                              |
| `--tui-label-receipts`            | `-t`  | Label receipt images in the TUI                                      |
| `--make-ai-labels`                | `-a`  | Auto-label receipt images using the AI extraction pipeline           |
| `--improve-manual-labels`         | `-i`  | Review/improve existing manual labels                                |
| `--edit-receipt`                  | `-e`  | Edit a receipt (rotate/crop) in the TUI                              |
| `--link-receipts-to-transactions` | `-l`  | Match receipts to bank transactions                                  |
| `--categorise-transactions`       | `-q`  | TUI: one rule per uncategorised bank transaction group (see H)       |
| `--check-categorisation`          |       | Report rows no rule matches and rows several rules match             |
| `--tag-backlog`                   |       | TUI: tags and traceability for labelled receipts and bank rows (I)   |
| `--backup [--push]`               |       | Encrypted snapshot of the finance root to the backup repository (J)  |
| `--list-backups`                  |       | Users and versions in the backup repository (J)                      |
| `--restore`                       |       | Put a snapshot back as a finance root; needs no `--config` (J)       |
| `--relink-images <folder> ...`    |       | Find the receipt photos again after a restore (J)                    |
| `--train [names]`                 |       | Train hledger-ai models, incl. `csv-linear` (transaction categories) |
| `--train-models`                  |       | Train/retrain AI models on accumulated labelled data                 |
| `--model <name>`                  |       | Which model to train: `setfit`, `qwen-lora`, or `all` (default)      |
| `--force-retrain`                 |       | Force retraining even if the dataset hasn't changed                  |

______________________________________________________________________

## H. Categorisation Rules

Every bank transaction must satisfy **exactly one** rule, whatever the order
of the rules (issue #25). The rules are data, not Python:
`categorisation_rules.yaml` in the finance root, next to `categories.yaml`.

```yaml
version: 1
rules:
- id: 12
  direction: debit            # debit | credit
  match:                      # every condition must hold
  - {field: payee, op: contains, value: VOORBEELD SUPERMARKT}
  unless:                     # the rule does not fire when a group holds
  - - {field: description, op: contains, value: TO GO}
  target: groceries:voorbeeld # a category path, or account:<holder:bank:type>
  source: tui
```

Fields: `payee`, `description`, `counter_account`, `own_account`, `amount`
(the float as Python prints it, e.g. `42.17`), `date`
(`YYYY-MM-DD-HH-MM-SS`), `text` (any of the three text fields). Ops:
`contains`, `starts_with`, `equals`, `any_of` (a list). Matching is case-
insensitive unless `case_sensitive: true`.

### H.1 Adding rules: the TUI

```bash
hledger_preprocessor --categorise-transactions --config config.yaml   # or -q
```

Uncategorised rows are grouped by payee (else description, else counter
account), largest group first. The groups come from the rows themselves,
not from the AI: the AI only proposes the category. For each group the
screen shows the rule being made as a sentence, one line per condition
(`Rule: expense where ‹payee› ‹contains› Shop  −  +`, then
`and ‹amount› ‹equals› 9.99  −  +`), the category field under it (with the category tree behind
Alt+n), the AI suggestions of the `csv-linear` model when one is trained,
the uncategorised rows the rule takes, and whether it is one-hot.

| Key              | Action                                                                   |
| ---------------- | ------------------------------------------------------------------------ |
| Enter            | Save the rule (the file is written at once) and show the next;           |
|                  | on a condition's value: go to the category                               |
| ← / →            | On a condition line: from the value to its op (‹contains›) and its       |
|                  | field (‹payee›), or past the value's end to its `−` and `+`              |
| ↑ / ↓            | On a field or op: pick another from the dropdown under the line (Enter:  |
|                  | back to the value); elsewhere in the rule: move between the lines        |
| Enter on − / +   | Remove this condition / add an `and` condition under it (`−` is grey on  |
|                  | the rule's only line)                                                    |
| Tab              | Complete the category: the common start of the matches, else             |
|                  | the first match (`groceries:s` → `groceries:supermarket`)                |
| ↓ / ↑ (category) | Fill in the next / previous choice: the AI suggestions before anything   |
|                  | is typed (↓ ↓ gives the second), else the matching categories; typing    |
|                  | goes on from it; after the last choice ↓ goes into the rows              |
| Ctrl+Delete      | In the category: cut up to and including the next `:` (also Alt+d, as    |
|                  | VS Code's terminal sends it)                                             |
| ↓ / ↑ (rows)     | Go through the rows (looping); Shift+Tab: back to the category           |
| Shift+Tab        | Switch between the rule and the category                                 |
| Alt+n            | Category tree: pick or create a category                                 |
| Alt+s            | Skip this group (it comes back at the end)                               |
| Alt+p            | Previous group                                                           |
| Alt+u            | Undo the last change, again for the one before: a saved rule (it leaves  |
|                  | the rules file and comes back on its group, as it was saved), Alt+g,     |
|                  | Alt+s / Alt+p, a condition added or removed, a pick, what was typed (one |
|                  | step per burst). Never past an Alt+m collapse of spellings               |
| Esc              | Quit                                                                     |

With a conflict only (the bottom bar shows them then):

| Key   | Action                                                              |
| ----- | ------------------------------------------------------------------- |
| Alt+w | This rule wins: the conflicting rules get an `unless`               |
| Alt+y | This rule yields: it gets an `unless` per conflicting rule          |
| Alt+g | Another category for the other rule's rows; Enter saves, Esc stops, |
|       | Alt+g again: the next other rule                                    |

Categories one letter apart (`groceries:bakery` / `groceries:bakkery`; a
digit changed into another digit does not count). A category typed that
does not exist shows, under the field, an existing one a letter away, the
letter that differs marked; ↓ fills it in. When a part of the category has
siblings one letter apart that all exist, a line asks "Collapse into 1
option?" and the bottom bar shows Alt+m:

| Key   | Action                                                               |
| ----- | -------------------------------------------------------------------- |
| Alt+m | List the spellings, most used first (rules, rows); ↑/↓ pick, Enter   |
|       | collapses into it (sub-categories added, rules renamed, the others   |
|       | removed from categories.yaml), Esc keeps them apart for this session |

In the category tree (Alt+n), a category being added stands in the tree
where it will be, its new branches and leaf highlighted; Enter creates it.

The rule is checked against every row a moment after the last key, so
typing is never held up; a key that saves or decides checks first.

A rule that also matches a row another rule already covers is not saved by
Enter: the store stays one-hot by construction. A red banner says so
(`✗ NOT ONE-HOT: 2 row(s) would get 2 rules`) and explains it from the
conditions and the rows' fields alone: the other rule with its category and
why both match (when the conditions prove it, that every row of one rule is
a row of the other; else, for a row, the field value that makes each
condition true). Colours show what each key does. The rows this rule takes
are white. The rows the other rule has too are listed once, half white and
half yellow. Then, in words:

```text
Alt+w: the white rows (21) and the white-yellow rows (13) get <this category>   (they had: none, <theirs>)
Alt+y: the white-yellow rows (13) keep <theirs>; the white rows (21) get <this category>
```

with "Same category either way" when both sides have the same category.
That outcome is worked out on a copy of the rules with the code that saves
them. Alt+w is what "most specific wins" would do when this rule is the
specific one; Alt+y when the existing rule is (a broad `payee contains X`
next to an existing `payee contains X via Y`). If the other rule's rows are
categorised wrong, Alt+g gives them another category. Or change this rule
(another field, op or value, an `and` condition) until it matches none of
those rows. Both ways are data, never order.

### H.2 Checking

`--check-categorisation` (and the pipeline pre-flight) lists every row no
rule matches (`UncategorisedTransactionError`) and every row several rules
match (`MultipleMatchError`). Hand edits of the YAML are caught here.

### H.3 Converting an old `private_logic.py`

```bash
python -m hledger_preprocessor.categorisation.rule_based.convert_private_logic \
    --config config.yaml [--private-logic path] [--keep]
```

Keeps every classification of the if/return code (the first matching block
used to win: later rules get an `unless` with the winner's conditions), gives
conditions that only ever matched the amount or the date that field, verifies
every row, and moves the Python file to `<finance root>/backup/`.

### H.4 The transaction model

`hledger_preprocessor --train csv-linear --config config.yaml` trains a light
text model on the rows the rules categorise (per finance root, private, in
`~/.hledger-ai/<root>-<hash>/`), evaluated on time-ordered folds against the
most-frequent-category baseline; `python -m hledger_ai --config config.yaml --status` shows it next to the receipt models. The TUI prefills the best
category per group with it, and the AI column of the preprocessed CSVs holds
its top category. A root without rules yet can borrow another root's model:

```yaml
ai:
  transaction_model_root: /home/you/finance
```

______________________________________________________________________

## I. Tags and Traceability

A category says *what* money went to; a tag says what it was *for*, across
categories: an event (`seaside-trip`) or a project (`garden-shed`). The
journal carries tags as hledger tags (`; garden-shed:, seaside-trip:`), so
`hledger bal tag:garden-shed` shows what a project cost, and the dashboard
has a "Cost per tag" chart. Two words are special: `traceable` and
`untraceable` say whether others (a bank, an insurer) can see a payment;
they become `traceable:yes` / `traceable:no`, and the dashboard's "Seen by
others" switch filters on them.

Describe events and projects in `tags.yaml` in the finance root (all keys
optional):

```yaml
seaside-trip:
  description: A week by the sea
  short: sea            # the name beside the event's bar in --tag-backlog
  from: 2023-05-15
  to: 2023-05-23
garden-shed:
  description: Wood and screws for the shed
```

While labelling (`--tui-label-receipts`), Alt+t opens the tag editor of
the receipt: events of the receipt's day are offered first, Tab completes.

### I.1 The backlog of what is labelled already

The requirements of this screen are TB-1 … in
`tui-image-labeller/requirements.md`.

```bash
hledger_preprocessor --tag-backlog --config config.yaml
```

One line per purchase, oldest first: a receipt, a bank row, or a receipt
paid by card together with its bank row (one line, tagged once). The screen
holds the column names, the list and one line of keys; nothing else.

```text
 date       event            | category        | tags        amount
 2023-05-14                  | groceries:shop  |              12.00 EUR        🧾 Corner Shop
 2023-05-15 ─┐ seaside-trip  | transport:train | luggage      80.00 EUR  🏦 👁  🧾 Railways
 2023-05-16  │ seaside-trip  | food:cafe       |              40.00 EUR  🏦 👁     Beach Cafe
 2023-05-23 ─┘ seaside-trip  | transport:train |              80.00 EUR  🏦 👁  🧾 Railways
 2023-05-27 ─╴ seaside-trip  | transport:toll  |               9.50 EUR  🏦 👁     Toll road
```

- **Event.** Each event of `tags.yaml` is a bar over its days, with its name
  (`short:`, else the name). A line that is in the event has a twig (`─`) to
  the bar; a line put in it outside its days has the twig and the name.
  Events whose days overlap stand beside each other. An event is not a tag:
  it is never in the tags column.
- **Category.** What the journal books: a bank row's rule (`(no rule)` /
  `(several rules)` when it has none or several), a cash receipt's own
  category, the bank rule for a card receipt.
- **Tags.** The line's tags, one after the other.
- **🏦** The line comes from a bank CSV (a bank row, or a receipt with its
  bank row).
- **👁** The payment is followable: others (a bank, an insurer) can see it.
  A bank row is, cash is not, until you say otherwise.
- **🧾** The line has a receipt photo.

Long values are cut with `…`; the highlighted line stays in the middle.

| Key         | Action                                                         |
| ----------- | -------------------------------------------------------------- |
| ↑ / ↓       | Previous / next line (PgUp/PgDn: ten, Home/End)                |
| e           | Put the line in an event (window), or take it out of its event |
| t           | Tags (window): a new one, or put one on the line / take it off |
| f           | Followable or not                                              |
| c           | Another bookkeeping category for the line (window)             |
| r           | Edit the line's receipt in the labeller                        |
| Enter       | Open the photo of the line's receipt; Esc closes it            |
| Ctrl+F      | Search the selected column, in a bar above the list            |
| Alt+← / →   | Select a column                                                |
| Shift+← / → | Make the selected column narrower / wider (remembered)         |
| q           | Quit                                                           |

**The start.** The screen is there at once: the page as it was left is
painted first, then the list as it was read last time takes over (keys
typed meanwhile are kept). Reading the receipts, the CSVs and the rules
takes many seconds, so it is done by another process, and only when the
config, a CSV, the rules or a label changed; what it finds comes into the
list while you use it. The very first start has nothing to show yet and
says `Reading the receipts and bank rows…` until the list is there.

**Events.** `e` opens a window: the events whose days hold the line's date
come first, so `e` Enter puts the line in the event of its days; then
**+ New event…**, then the other events (a line can be put in an event of
other days). `e` on a line that is in an event takes it out. A new event is
made in a form under the list (name, from, to; the dates start as the
line's date) and written to `tags.yaml`; the line is put in it. While the
form is open, Ctrl+↑/↓ (or PgUp/PgDn) scroll the list, to look up the last
purchase of the event. A `short:` name can be added in `tags.yaml`.

`→` on an event in that window (Alt+Enter too; a terminal cannot tell
Shift+Enter from Enter) opens the event's own menu: **Edit name and
dates** (the same form, filled in; with another name the lines in the
event follow) or **Delete** (`d`, and `d` once more: its lines are taken
out and the event leaves `tags.yaml`).

**Tags.** `t` opens a window with **+ New tag…** and the known tags, with
how many lines have each; `✓` marks those of the line. Letters typed keep
only the tags that hold them, as an autocomplete does (Backspace takes a
letter back; what matches nothing becomes the name of the new tag). Enter
puts the tag on the line or takes it off. Alt+←/→ sort the list by name or
by use (shown in the window's top right corner, remembered). Delete, and
Delete once more, deletes a tag: off every line and out of `tags.yaml`.

**Category.** `c` opens a window with the categories of `categories.yaml`
(type to find one; what matches nothing can be made as a new category).
Where the change is made follows from what the journal books:

- a cash receipt: the category in its label;
- a bank row, or a receipt with its bank row: the rule of
  `categorisation_rules.yaml` that books it. When that rule books other
  lines too, a second window asks: **This line only** (the line gets a
  rule of its own and the old rule no longer fires for it) or **All N
  lines its rule books** (the rule gets the other category). A line without
  a rule gets a rule of its own. A line that several rules match is for
  `--categorise-transactions`.

**Editing a receipt.** `r` opens the receipt of the line in the labeller,
filled in as it is (the same as `--edit-receipt PHOTO`). The labeller takes
the terminal and needs some seconds to start; when it ends, the list comes
back and is read again.

**Search.** Ctrl+F opens a bar above the list for the selected column
(the description at first). The list follows each key typed; `*` stands
for anything (`fr*e` finds "France"), case does not matter, and with
several words all must match. Alt+←/→ change the column. ↑/↓ (or Enter)
go to what is found with the search still on: from there the keys are the
list's again (`e`, `t`, `f`, …), and Ctrl+F goes back into the bar. Esc,
or one more Backspace on an empty bar, ends the search.

**Columns.** Alt+←/→ select a column (marked in the column names): it is
the one searched, and Shift+←/→ move the line after it (event, category
and tags can be made wider or narrower). The widths, the selected column
and the line the cursor was on come back at the next start; they are kept
in `.tag_backlog_view.json` in the finance root.

In VS Code's terminal, Ctrl+F, Alt+←/→ and Ctrl+↑/↓ only reach the screen
with `"terminal.integrated.sendKeybindingsToShell": true`.

Every change is written when it is made.

**Where it is written.** A receipt's tags go into its label (only its
`tags` key changes; followable as the word `traceable` or `untraceable`).
Bank rows without a receipt get their tags in `transaction_tags.yaml` in
the finance root; the pipeline adds them to the journal. Run the pipeline
afterwards to see the tags in the journal and on the dashboard. The
screen keeps three files of its own in the finance root:
`.tag_backlog_items.json` (the list as read last), `.tag_backlog_page.json`
(the page as it was left) and `.tag_backlog_view.json`; all three can be
deleted, the list is then read again.

______________________________________________________________________

## D. Receipt Workflow

1. **Rotate & crop** — `--edit-receipt` opens the OpenCV TUI. Arrow keys move
   crop corners (10% steps), Alt switches corners, `r` rotates, Enter saves.

1. **Label** — `--tui-label-receipts` opens the urwid TUI where you enter
   amount, date, store, category, and payment account for each receipt.

1. **Match to transactions** — `--link-receipts-to-transactions` matches
   labelled receipts to bank CSV rows using date window (`matching_algo.days`),
   amount tolerance (`matching_algo.amount_range`), and optional day/month swap.

______________________________________________________________________

## E. Developer Instructions

### E.1 Setup

```sh
conda env create --file environment.yml
conda activate hledger_preprocessor
pip install -e .
pre-commit install
```

### E.2 Tests

```sh
python -m pytest                                           # all tests
python -m pytest test/unit -v                              # unit only
python -m pytest test/e2e -v                               # end-to-end only
python -m pytest test/e2e/test_gif_2b_label_receipt.py -v  # single test
```

Test structure:

```
test/
├── conftest.py          # shared fixtures (temp_finance_root)
├── unit/                # pure logic tests
├── integration/         # multi-component tests with fixtures
├── e2e/                 # full workflow tests (GIF generation)
├── fixtures/            # test data (categories, configs, receipts, etc.)
└── helpers/             # assertions, generators, seeders
```

### E.3 GIFs & User Stories Site

```sh
# Set up the demo environment first
python -m gifs.automation.setup_test_environment

# Build options
./build_userstories.sh --gifs                        # re-record all GIFs
./build_userstories.sh --gif 2b_label_receipt        # re-record one GIF
./build_userstories.sh --site --serve                # build site + serve on :8059
./build_userstories.sh --gif 2b_label_receipt --site --serve  # GIF + site + serve
./build_userstories.sh --dry-run                     # preview what would run
./build_userstories.sh --help                        # all options
```

Each GIF demo lives in `gifs/<name>/` with a `generate.sh`, `recordings/`, and
`output/`. The Python automation modules are in `gifs/automation/`.

### E.4 Publish pip package

```sh
rm -rf build dist
python -m build
pip install -e .                  # local install
python3 -m twine upload dist/*   # upload to PyPI
```

### E.5 Sphinx documentation

```sh
pip install -e .
cd docs
pip install -r requirements.txt
make html
# View at docs/build/html/index.html
```

Add manual documentation as `.md` files in `docs/source/manual_documentation/`
and reference them in `docs/source/manual.rst`.

______________________________________________________________________

## F. Receipt-Transaction Matching Algorithm

For each receipt:

1. Find all accounts involved with the receipt
1. Get the receipt's transaction date and amount
1. For each relevant account, find transactions within `matching_algo.days`
   days that match `matching_algo.amount_range` tolerance
1. If exactly 1 match: auto-link
1. If 0 matches and `days_month_swap` is true: retry with month/day swapped
1. If 0 matches still: prompt user to widen margins or check data
1. If 2-14 matches: rank by weighted closeness score (date 50%, amount 30%,
   time 20%) and let user pick
1. If 15+ matches: prompt user to narrow margins

______________________________________________________________________

## G. Local AI Models

The `hledger-ai` package provides self-hosted AI features via
[Ollama](https://ollama.com/):

- **Receipt extraction** — VLM (Qwen3-VL-2B) extracts date, shop, items,
  totals from receipt images and suggests them in the TUI.
- **Transaction classification** — SetFit few-shot classifier + Qwen3-0.6B
  zero-shot cascade assigns spending categories to bank CSV transactions.

### G.1 Install Ollama and pull models

```sh
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull the required models
ollama pull qwen3-vl:2b    # Vision-language model for receipts
ollama pull qwen3:0.6b     # Text model for classification/category
```

### G.2 Configure AI in config.yaml

Add an `ai:` section to your config:

```yaml
ai:
  ollama_url: "http://localhost:11434"
  models_dir: "~/.hledger-ai/models"
  feedback_dir: "~/.hledger-ai/feedback"
  vlm_model: "qwen3-vl:2b"
  text_model: "qwen3:0.6b"
  auto_accept_threshold: 0.9
  suggest_threshold: 0.3
```

### G.3 AI-assisted receipt labelling

When `ai:` is configured, `--tui-label-receipts` automatically runs the
extraction pipeline on each receipt image and pre-populates TUI fields
with AI suggestions (date, shop, items, totals, category). Suggestions
appear in the sidebar — press **Alt+U** to accept an AI suggestion.

### G.4 Auto-label receipts (non-interactive)

```sh
hledger_preprocessor --make-ai-labels --config config.yaml
```

Runs the extraction pipeline on all unlabelled receipt images and saves
JSON labels. Already-labelled images are skipped.

### G.5 Train AI models

Train the transaction classifier on your accumulated labelled data:

```sh
# Train all eligible models (SetFit + Qwen LoRA)
hledger_preprocessor --train-models --config config.yaml

# Train only SetFit (fast, needs 8+ examples per category)
hledger_preprocessor --train-models --model setfit --config config.yaml

# Train only Qwen LoRA (needs 50+ examples, GPU recommended)
hledger_preprocessor --train-models --model qwen-lora --config config.yaml

# Force retrain even if the dataset hasn't changed
hledger_preprocessor --train-models --force-retrain --config config.yaml
```

Training uses a SHA-256 hash of the sorted, deduplicated dataset to skip
retraining when the data hasn't changed. Use `--force-retrain` to override.

Optional dependencies for training:

```sh
pip install hledger-ai[setfit]     # SetFit few-shot classifier
pip install hledger-ai[finetune]   # Qwen LoRA fine-tuning (requires GPU)
```

### G.6 Correction feedback loop

When you override an AI suggestion in the TUI, the correction is logged
to `~/.hledger-ai/feedback/corrections.jsonl`. These corrections are
automatically included in the training dataset the next time you run
`--train-models`, continuously improving accuracy.
