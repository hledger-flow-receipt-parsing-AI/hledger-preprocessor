# User Stories — hledger-preprocessor

This document contains detailed user stories for the hledger-preprocessor
ecosystem. Each story follows the format:

> **As a** [persona], **I want to** [action], **so that** [benefit].

Stories are organised by the 5-step workflow shown in the README, followed by
cross-cutting concerns. Stories marked *[NOT YET IMPLEMENTED]* describe
functionality that does not yet exist in the codebase.

*This file is auto-generated from `user_stories/dag/userstory_dag_data.yaml`.*
*Edit the YAML, then run `python user_stories/dag/generate_userstory_artifacts.py -a`.*

______________________________________________________________________

## Step 1a: Account Configuration

### US-1a.1 — Configure a single bank account with CSV import

**As a** user with one bank account,
**I want to** add my bank account (e.g. Triodos checking) to `config.yaml` with its CSV column mapping,
**so that** hledger-preprocessor knows how to parse my bank statement CSV file into transactions.

**Acceptance criteria:**

- `config.yaml` contains an entry under `accounts:` with `account_holder`, `bank`, `account_type`, `input_csv_filename`, and `csv_column_mapping`.
- Running `hledger_preprocessor --config config.yaml --new-setup` successfully parses the CSV and creates the hledger-flow import directory structure (`import/{account_holder}/{bank}/{account_type}/{year}/`).

______________________________________________________________________

### US-1a.2 — Configure multiple bank accounts

**As a** user with accounts at multiple banks (e.g. Triodos checking and ING savings),
**I want to** define each bank account separately in `config.yaml`,
**so that** all my bank statement CSVs are parsed and combined into a single set of journals.

**Acceptance criteria:**

- Each account has its own `csv_column_mapping` to handle different CSV formats.
- Each account produces its own import subdirectory.
- All accounts are included in the final `all-years.journal`.

______________________________________________________________________

### US-1a.3 — Configure a cash wallet (no CSV)

**As a** user who also pays with cash,
**I want to** define a cash wallet account that has no CSV input file,
**so that** cash receipts can be recorded as transactions from my wallet without needing a bank CSV.

**Acceptance criteria:**

- The wallet account entry in `config.yaml` has no `input_csv_filename`.
- Receipt labels that reference this wallet are still converted into journal postings.
- Cash transactions appear in the final journal under the wallet account (e.g. `Assets:Wallet:EUR`).
- Multiple wallets of the same type can be configured (e.g. a portemonnaie, a piggy bank, and a sock above the fireplace), each as a separate account entry in `config.yaml`.
- During receipt labelling (Step 2b), the TUI presents all wallet accounts so the user can pick which physical wallet the cash came from.

______________________________________________________________________

### US-1a.4 — Configure a cryptocurrency exchange account

**As a** user who buys cryptocurrency,
**I want to** configure a crypto exchange account (e.g. Kraken) with its CSV export format,
**so that** my crypto purchases and sales are tracked in hledger alongside my fiat transactions.

**Acceptance criteria:**

- The CSV column mapping handles crypto-specific fields (e.g. trading pair, fee currency).
- Transactions are recorded in the correct commodity (e.g. BTC, ETH, XMR).
- The journal balance report can show crypto holdings converted to a base currency (e.g. EUR) using exchange rates.

______________________________________________________________________

### US-1a.5 — Configure matching algorithm parameters

**As a** user who wants control over how receipts are matched to CSV transactions,
**I want to** configure the matching algorithm's date tolerance, amount margin and day/month swap behaviour in `config.yaml`,
**so that** the matcher's strictness fits my banking situation (e.g. some banks post transactions 1-3 days late).

**Acceptance criteria:**

- `matching_algo.days` controls the global default +/- day window for candidate search.
- `matching_algo.amount_range` controls the global default amount tolerance (0 = exact).
- `matching_algo.days_month_swap` enables automatic DD-MM / MM-DD swap retry.
- `matching_algo.multiple_receipts_per_transaction` controls whether one CSV transaction can be linked to multiple receipts.
- Per-account overrides: each account entry in `config.yaml` can optionally specify its own `matching_algo` section that overrides the global defaults (e.g. a bank that posts 3 days late gets `days: 4` while the default is 2). *[NOT YET IMPLEMENTED]*

______________________________________________________________________

### US-1a.6 — Configure base currency for reporting

**As a** user whose bank account is in EUR but who sometimes receives statements in other currencies,
**I want to** set a `base_currency` for each account in `config.yaml`,
**so that** the preprocessor knows the denomination of each CSV and can convert foreign amounts during matching.

**Acceptance criteria:**

- Each account has a `base_currency` field (e.g. `EUR`, `USD`, `GBP`).
- The matching algorithm uses the base currency when comparing receipt amounts to CSV amounts.

______________________________________________________________________

### US-1a.7 — Configure multi-row CSV merging for exchanges with split transactions

**As a** user whose crypto exchange (e.g. Kraken) exports each trade as two separate CSV rows (a spend row and a receive row) linked by a shared reference ID,
**I want to** configure a `merge_column` in `config.yaml` (or via the TUI) that tells the preprocessor which column links rows of the same transaction, so that paired rows are merged into single atomic hledger transactions with correct cost notation,
**so that** Kraken-style split CSV exports produce the same unified journal entries as exchanges that use single-row atomic formats (e.g. Bitvavo), with proper `@@` total-cost notation, correct buy/sell direction for any currency pair (fiat-to-crypto, crypto-to-fiat, crypto-to-crypto, fiat-to-fiat), and explicit fee postings.

**Acceptance criteria:**

- `config.yaml` supports an optional `merge_column` field per account, specifying the 0-indexed CSV column that links multi-row transactions.
- The TUI CSV mapping flow asks whether multiple rows represent one transaction and which column links them, when a split_column is configured.
- A Kraken template is auto-detected with `merge_column: 1` (the refid column) and four split groups (spend, receive, deposit, withdrawal).
- Spend+receive row pairs with the same merge key are merged into a single `GenericCsvTransaction` with computed `quote_price`, `quote_cost`, `received_amount`, `received_currency`, and `fee_currency` fields.
- Buy vs sell determination uses `Currency.get_fiat()` (not amount comparison), so crypto-to-crypto trades (e.g. ETH to BTC), cross-currency buys (e.g. USD to BTC on EUR account), and fiat-to-fiat conversions all produce correct journal entries.
- The hledger rules use `@@` (total cost) notation when `merge_column` is set, avoiding floating-point rounding errors from per-unit `@` notation.
- The buy rule matches any fiat `base_currency` (not just the account's own fiat), and the sell rule uses multiple AND-ed negative-match conditions to exclude all known fiat codes.
- Fees are extracted from whichever side (spend or receive) has a non-zero fee, and posted explicitly to `expenses:fees:{bank}`.
- Single-row groups (deposits, withdrawals) pass through unchanged.
- Existing single-row exchange imports (e.g. Bitvavo with `@` per-unit notation) are not affected — `@@` is only used when `merge_column` is configured.

______________________________________________________________________

## Step 1b: Category Configuration

### US-1b.1 — Define hierarchical spending categories

**As a** user setting up my bookkeeping for the first time,
**I want to** define a tree of spending categories in `categories.yaml` (e.g. `groceries: { ekoplaza: {}, supermarket: {} }`),
**so that** every transaction can be classified into a meaningful category that maps to an hledger account path like `Expenses:Groceries:Ekoplaza`.

**Acceptance criteria:**

- `categories.yaml` supports arbitrary nesting depth.
- Category names are used as hledger account path segments.
- The TUI receipt labeller shows these categories as suggestions.

______________________________________________________________________

### US-1b.2 — Add a new category after initial setup

**As a** user who discovers a new type of expense (e.g. `repairs:bike`),
**I want to** add a new category to `categories.yaml` without breaking existing categorised transactions,
**so that** I can evolve my category taxonomy over time.

**Acceptance criteria:**

- Adding a new leaf or branch to `categories.yaml` does not invalidate previously labelled receipts or classified transactions.
- The new category appears in the TUI labeller and the rule-based classifier.
- A category can also be made without opening the file: from the category list while labelling ("+ new category...", US-2b.17), from the category tree of the categorisation screen (US-C.6) and from the category window of the tag backlog (US-T.6). Each writes it to `categories.yaml`.

______________________________________________________________________

### US-1b.3 — Use categories for income as well as expenses

**As a** user tracking both income and expenses,
**I want to** define income categories (e.g. `income: { salary: {} freelance: {} }`) alongside expense categories,
**so that** credits in my bank CSV are classified under income accounts.

**Acceptance criteria:**

- The rule-based classifier distinguishes debit (expense) from credit (income) transactions and applies the correct category tree.
- The journal contains both `Expenses:*` and `Income:*` postings.

______________________________________________________________________

## Step 2a: Receipt Image Processing

### US-2a.1 — Rotate a receipt image

**As a** user who photographed a receipt at the wrong angle,
**I want to** rotate the image 90/180/270 degrees using an interactive OpenCV window,
**so that** the text is readable for labelling and AI inference.

**Acceptance criteria:**

- Pressing `r` rotates 90 degrees clockwise; `l` rotates counter-clockwise.
- Pressing `Backspace` undoes the last rotation.
- Pressing `Enter` saves the rotated image and a metadata JSON with the rotation angle.
- Pressing `q` skips the image without saving.

______________________________________________________________________

### US-2a.2 — Crop a receipt image

**As a** user whose receipt photo contains background clutter,
**I want to** draw a crop rectangle on the image using arrow keys and save only the cropped region,
**so that** the receipt content fills the frame and is easier to read.

**Acceptance criteria:**

- Arrow keys move the active corner in 10% steps.
- `Alt` switches between top-left and bottom-right corners.
- A green rectangle shows the crop boundary in real-time.
- A red crosshair marks the active corner.
- Pressing `Enter` saves the cropped image and metadata.
- Crop coordinates are stored as normalised [0-1] values.
- The arrow key step size (default 10%) should be configurable in `config.yaml`. *[NOT YET IMPLEMENTED]*

______________________________________________________________________

### US-2a.3 — Process a batch of receipt images

**As a** user with 20+ receipt photos from the past month,
**I want to** rotate and crop all images in sequence, navigating forward and backward through the batch,
**so that** I can process all my receipts in one session without restarting the tool.

**Acceptance criteria:**

- After saving one image, the next unprocessed image is shown automatically.
- The user can go back to the previous image to re-do it.
- Already-processed images are skipped (metadata file exists).
- One window stays open for the whole batch and keeps the place and size the user gave it; only the image in it changes.
- Before the first window is needed, a check says how to repair a set-up that cannot open one (a headless OpenCV build, no display) instead of crashing halfway through the batch.

______________________________________________________________________

### US-2a.4 — Group several photos of one receipt

**As a** user who photographed a long receipt in two parts, or took the same photo twice,
**I want to** say which photos belong to the same receipt before I label them,
**so that** one receipt gets one label, however many photos I took of it.

**Acceptance criteria:**

- `hledger_preprocessor --group-receipts` (on its own, or together with `--tui-label-receipts`) groups the photos that have no label yet; photos that have a label are left out.
- Byte-identical photos (same SHA-256) are put in one group without asking.
- The other photos are shown two at a time in one window, the first photo of the current group beside the next photo: `n` starts a new receipt, `g` adds the photo to the current group, `p` adds it and makes it the first photo of the group, `x` leaves the photo out, `q` or `Esc` stops.
- The grouping is saved after every answer (`image_grouping.json`), so stopping halfway loses nothing; `--regroup` asks again when a saved grouping exists.
- The first photo of a group is the one that is cropped and shown while labelling; the label lists every photo of the group (`raw_img_filepaths`).

______________________________________________________________________

## Step 2b: Receipt Labelling

### US-2b.1 — Label a simple same-currency card receipt

**As a** user who paid for groceries at Ekoplaza with my Triodos debit card in EUR,
**I want to** fill in the receipt date, shop, category, amount, currency, and payment account using the TUI,
**so that** a structured JSON receipt label is created that can later be matched to my bank CSV and imported into hledger.

**Acceptance criteria:**

- The TUI prompts for: date/time, category, account, currency, amount paid, change returned, and at least one bought item.
- The resulting JSON contains a `Receipt` object with `the_date`, `shop_identifier`, `receipt_category`, `net_bought_items` (with `account_transactions` referencing the Triodos account).
- The JSON is saved to the `receipt_labels_dir`.
- The receipt label JSON filename includes a deterministic hash derived from the receipt content, so that duplicate labels can be detected.
- Given a receipt label JSON, the system can locate the corresponding receipt photograph (via `raw_img_filepath`).
- Given a receipt photograph, the system can locate any existing receipt label JSON that references it.

______________________________________________________________________

### US-2b.2 — Label a cash receipt

**As a** user who paid for coffee with cash from my EUR wallet,
**I want to** select the cash wallet account (no CSV) during labelling,
**so that** the receipt is recorded as a cash expense and does not try to match against a bank CSV.

**Acceptance criteria:**

- The TUI shows the cash wallet among account choices.
- The receipt JSON references the wallet account.
- During matching (Step 3), receipts on wallet accounts are skipped (no CSV to match against).

______________________________________________________________________

### US-2b.3 — Label a foreign-currency receipt

**As a** user who withdrew 100 GBP from a London ATM with my Triodos card, whose account is in EUR,
**I want to** label the withdrawal with the GBP amount received, the EUR amount debited and the exchange rate,
**so that** the matching algorithm later knows to apply a currency conversion when searching my EUR bank CSV.

**Acceptance criteria:**

- The TUI allows selecting GBP (or any Currency enum value) as the receipt currency.
- The receipt JSON has `currency: GBP` in the account transaction.
- The account's `base_currency` (EUR) differs from the receipt currency (GBP), which triggers the alternate currency matching flow.

______________________________________________________________________

### US-2b.4 — Label a split-payment receipt (card + cash)

**As a** user who paid for a 50 EUR dinner: 30 EUR by card (Triodos) and 20 EUR in cash (wallet),
**I want to** add two account transactions to the same receipt (one for the card, one for cash),
**so that** the 30 EUR card portion is matched to my bank CSV and the 20 EUR cash portion is recorded as a wallet expense.

**Acceptance criteria:**

- After entering the first account+amount, the TUI asks "Add another account? (y/n)".
- Answering "y" prompts for a second account, currency, and amount.
- The receipt JSON has two `account_transactions` in `net_bought_items`.
- During matching, only the card portion is matched to the bank CSV; the wallet portion is recorded directly.
- The system can list/identify all receipts that used combined payments (i.e. receipts with 2+ account transactions), so the user can review split payments. *[NOT YET IMPLEMENTED]*

______________________________________________________________________

### US-2b.5 — Label a receipt with returned items

**As a** user who bought 3 items at a shop but returned 1 defective item on the same receipt,
**I want to** enter both `net_bought_items` and `net_returned_items`,
**so that** only the net amount (bought minus returned) is matched to my bank statement.

**Acceptance criteria:**

- The TUI allows adding items to both bought and returned sections.
- The receipt JSON contains separate `net_bought_items` and `net_returned_items` ExchangedItem entries.
- The net exchange amount used for matching is the difference between bought and returned.

______________________________________________________________________

### US-2b.6 — Use AI suggestions during manual labelling

**As a** user who wants to speed up receipt entry,
**I want to** see, for the question I am on, the values that models trained on my own earlier labels (hledger-ai, US-AI.1) read from the receipt photo, ranked in the "AI suggestions" panel of the TUI,
**so that** I can take a suggestion with one key instead of typing every field manually.

**Acceptance criteria:**

- The "AI suggestions" panel lists up to five candidates for the focused question, best first, each with its confidence and the key that takes it: `Alt+a` the first, `Alt+b` the second, up to `Alt+e` (`Alt+u` also takes the first).
- Confidence is shown in that panel only, never behind the choices of a list; a plain digit still answers a multiple-choice question with the choice of that number.
- Before any answer the suggestions come from the photo alone; every answer the user confirms re-ranks the suggestions of the questions that follow (the category narrows down the shop, the shop the payment account).
- A suggestion never replaces a value the user typed or confirmed.
- An empty suggestion means "leave this question empty" (most receipts print no subtotal); the panel calls it "nothing".
- Pressing `Ctrl+U` applies the top history suggestion (from previously entered values).
- Tab auto-completes if there is exactly one matching suggestion.
- `--skip-ai` labels without suggestions (saves power and start-up time); without trained models the panel stays empty and labelling works as before.

______________________________________________________________________

### US-2b.7 — Edit an existing receipt label

**As a** user who made a mistake in a previously saved receipt label,
**I want to** re-open the receipt in the TUI with all fields pre-filled from the existing JSON,
**so that** I can correct a single field without re-entering everything.

**Acceptance criteria:**

- Running `hledger_preprocessor --edit-receipt` lists the labelled receipts (date, total, photo) to choose from; `--edit-receipt PHOTO` opens the receipt of that photo at once, without the list.
- The existing receipt JSON is loaded and pre-fills all TUI fields; AI suggestions never replace those answers.
- The label file is written again only when something was changed, in the same place: the old receipt label is replaced (not duplicated).
- The tag backlog opens the receipt of a line this way (US-T.7).

______________________________________________________________________

### US-2b.8 — Fully automated AI receipt labelling *[NOT YET IMPLEMENTED]*

**As a** user with hundreds of receipt images,
**I want to** run a fully automated AI pipeline that converts receipt images to structured JSON labels without any manual input,
**so that** I can process a large backlog of receipts quickly.

**Acceptance criteria:**

- A model that runs on my own computer extracts date, shop, items, amounts, and tax from the image.
- The AI output is converted into a `Receipt` object that the pipeline books like a manual label.
- A confidence threshold (`ai: auto_accept_threshold`) determines whether the result is auto-saved or flagged for human review.
- A first step exists today: `hledger_preprocessor --make-ai-labels` sends every receipt image to a vision model served by a local Ollama and writes what it read to `<image>_ai_label.json`. These drafts are not yet turned into the receipt labels the pipeline books.

______________________________________________________________________

### US-2b.9 — Date-range error feedback during receipt labelling

**As a** user labelling a receipt dated 2025-03-15 for my Triodos checking account whose CSV only has transactions up to 2025-02-28,
**I want to** the TUI to show a directional error message in the sidebar panel (e.g. "CSV ends at 2025-02-28, receipt date is 15 days later") and turn the account widget red,
**so that** I know exactly whether to update the CSV or correct the receipt date, without having to wait until the matching step to discover the problem.

**Acceptance criteria:**

- When the receipt date is after the CSV's latest transaction, the sidebar shows "CSV ends at {max_date}. Receipt date is {N} day(s) later."
- When the receipt date is before the CSV's earliest transaction, the sidebar shows "CSV starts at {min_date}. Receipt date is {N} day(s) earlier."
- When the CSV has no transactions for the account, the sidebar shows "No CSV transactions for this account."
- The account widget turns red on error and reverts to normal when the user corrects the date or selects a different account.
- All subsequent questions remain visible (not removed) so the user can see what is ahead.
- The user can navigate back to the date field, correct it, and have the validation re-run automatically on reconfiguration.

______________________________________________________________________

### US-2b.10 — Inline matching CLI when no unique CSV match

**As a** user labelling a receipt whose amount does not uniquely match a CSV transaction (0 or more than 1 candidates),
**I want to** the TUI to block forward progress and let me either correct the amounts/dates or launch the existing matching CLI inline (with options to widen date/amount range, add conversion rate, or pick from multiple candidates),
**so that** I can resolve the mismatch immediately without finishing the receipt and coming back to fix it in a separate step 3 session.

**Acceptance criteria:**

- When the amount check finds 0 or >1 matches, a horizontal choice widget appears after "Add another account (y/n)?" with two options: "Correct amounts/dates" and "Enter matching CLI".
- Choosing "Correct amounts/dates" removes the choice widget and returns focus to the amount field.
- Choosing "Enter matching CLI" suspends urwid, runs the 5-option matching CLI (widen date, widen amount, add conversion rate, check receipt, check transactions), and resumes the TUI when done.
- If the matching CLI resolves the match (unique match found after widening), the TUI resumes with green amount fields and the updated config margins.
- If the user selects "Check receipt" in the matching CLI, they are returned to the active TUI (since the receipt does not yet fully exist).
- For >1 candidates (ambiguous match), the matching CLI shows the numbered candidates so the user can pick one (existing `handle_few_matches` flow).
- The choice widget is automatically removed when a unique match is found (e.g. after correcting a typo).
- Calling the mismatch check multiple times does not inject duplicate choice widgets.

______________________________________________________________________

### US-2b.11 — Every question starts with the AI's best guess

**As a** user whose trained models are right most of the time,
**I want to** have every question of a receipt start with its best suggestion filled in,
**so that** I only correct the guesses that are wrong and move past the others with Enter, instead of approving each value.

**Acceptance criteria:**

- Every question the models have a suggestion for starts with the best suggestion it can take (a choice that is in the list, an existing category, a valid amount or date).
- `Enter` moves on and confirms the guess; the first key typed on a guess replaces it (typing `2` on a prefilled choice `1` gives 2, not 12).
- A guess the user has not touched follows the re-ranking after each confirmed answer (US-2b.6); what the user typed or picked is never replaced, nor is the label of a receipt that is opened again (US-2b.7).
- Moving back to an earlier question confirms nothing.
- An optional amount can be guessed as "nothing": the subtotal stays empty when the models expect none, and moving past it empty counts as an answer.
- The confidence of a guess and the alternatives stay in the "AI suggestions" panel.

______________________________________________________________________

### US-2b.12 — See on the photo where a suggestion comes from

**As a** user who wants to check an AI suggestion at a glance,
**I want to** see thin light-green boxes on the receipt photo around the printed text behind the first suggestion of the question I am on,
**so that** I see where a value was read, or what made the model choose it, without searching the receipt.

**Acceptance criteria:**

- For an amount, a date or a time the boxes are around every printed line that shows the suggested value.
- For a category, payment account, currency or shop the boxes are around the (at most three) pieces of text that pushed the model most towards its answer.
- The boxes follow the focus: another question shows its own boxes.
- `Alt+h` turns the boxes off and on while labelling; `--no-receipt-highlights` starts without them.
- A question whose answer is the same in all labels (one currency) shows no boxes.

______________________________________________________________________

### US-2b.13 — Skip a receipt for now

**As a** user labelling a batch who meets a receipt I cannot fill in right now,
**I want to** skip it with one key,
**so that** I go on with the next receipt and the skipped one comes back the next time I label.

**Acceptance criteria:**

- `Alt+s`, or a click on "[ Skip receipt: Alt+s ]" at the top right, opens a red dialog "Skip this receipt?".
- "No" has the focus, so an `Enter` by accident skips nothing; `y` skips, `n` or `Esc` goes back to the questions, which keep their answers.
- A skipped receipt gets no label and the answers given for it are not kept; labelling goes on with the next receipt.
- The receipt is offered again the next time receipts are labelled.
- Skipping is offered only while receipts are labelled one after the other, not while a single receipt is edited (US-2b.7).

______________________________________________________________________

### US-2b.14 — Tag a receipt while labelling

**As a** user who buys things for an event or a project (a week by the sea, a garden shed) across many categories,
**I want to** give the receipt I am labelling one or more tags,
**so that** the journal can later add up what the event or the project cost (US-T.5).

**Acceptance criteria:**

- `Alt+t` opens a small tag editor at any question. Tags are not a question of their own, so a receipt without tags takes no extra key.
- The editor offers the tags of `tags.yaml` (US-T.1) and the tags used on earlier receipts; events whose days hold the receipt's date come first.
- `Tab` completes the tag being typed, `Enter` keeps the tags, `Esc` cancels.
- The tags of the receipt stay in sight at the top right ("Tags (Alt+t): seaside-trip").
- The words `traceable` and `untraceable` say whether others can see the receipt's payments (US-T.4).
- The tags are saved in the receipt's label (`tags`).

______________________________________________________________________

### US-2b.15 — Find the shop's address by typing a few letters

**As a** user whose list of known shop addresses has grown past a hundred entries,
**I want to** type a few letters of the shop in the address list, and get suggestions when I have to enter a new address by hand,
**so that** I see at once whether the shop is known, and a new shop takes a few keys instead of six typed fields.

**Acceptance criteria:**

- In "Select Shop Address", typed letters keep only the addresses that contain them ("bio" keeps every address with "bio" in it); `*` stands for anything ("bio\*xz"); upper and lower case and accents do not matter.
- `Backspace` takes a letter back and `Esc` clears the letters; "manual address" always stays in the list as the way out.
- Digits never filter: a number still selects the choice with that number in the full list.
- A shop entered by hand on one receipt is in the address list of the next receipt of the same run.
- After "manual address", the name, street, house number, zipcode, city and country each get suggestions read from the receipt, and the usual city and country of a shop; the addresses of known shops are not offered there.

______________________________________________________________________

### US-2b.16 — Set aside a receipt that is not mine

**As a** user who finds a receipt among my photos that somebody else paid, so no payment of mine matches it,
**I want to** say "This receipt is not mine" in the menu that appears when no bank payment matches,
**so that** it leaves my bookkeeping without being thrown away: its photos and the answers given so far stay available as training data.

**Acceptance criteria:**

- The inline matching menu of the labeller (US-2b.10) offers "6. This receipt is not mine (move it to the training dataset)".
- The files that would move are listed first; only an explicit yes moves them, a no keeps the questions and their answers.
- The original, rotated and cropped photos, their processing metadata and any label move to `receipt_training_dataset/<image name>/` in the finance root, next to the answers typed so far (`partial_label.json`) and a record of where each file came from (`moved_from.json`).
- Files are moved, never deleted; a move that fails is undone.
- Labelling goes on with the next receipt.
- The later matching step (Step 3) does not offer this option: it cannot abandon a receipt that is labelled already.

______________________________________________________________________

### US-2b.17 — Pick the category from a list that filters while typing

**As a** user with hundreds of categories and sub-categories,
**I want to** type part of a category and pick it from a list under the field,
**so that** I find the category in a few keys, and a typo can never become a new category by accident.

**Acceptance criteria:**

- Typing in the "Bookkeeping expense category" question filters the categories of `categories.yaml`; a list under the field shows the matches and how many of all categories they are.
- `Up`/`Down` highlight a match, `Enter` takes it and moves on, `Tab` puts it in the field, `Esc` closes the list.
- The field accepts only a category that exists: with any other text it turns red and stays on the question.
- "+ new category..." at the top of the list opens the screen where a category is made on purpose (US-1b.2).
- While the field is empty no row is highlighted, so an `Enter` by accident picks nothing.

______________________________________________________________________

## Step 3: Receipt-to-CSV Transaction Matching

### US-3.1 — Auto-match a simple same-currency receipt

**As a** user who paid 42.17 EUR at Ekoplaza by card on 2025-01-15 and my Triodos CSV contains a debit of 42.17 EUR on the same date,
**I want to** run the matching algorithm and have it auto-link the receipt to the CSV transaction without any TUI interaction,
**so that** the receipt is connected to the bank transaction and I do not get a duplicate double-entry posting.

**Acceptance criteria:**

- The matcher searches transactions within +/- `matching_algo.days` of the receipt date.
- Exactly 1 transaction matches on date and amount.
- The receipt JSON is updated with an `original_transaction` reference containing the CSV transaction hash.
- The CSV transaction is updated with the receipt reference.
- No TUI is shown (auto-link path: `len(matches) == 1`).

______________________________________________________________________

### US-3.2 — Match a foreign-currency withdrawal receipt to a bank CSV in a different currency

**As a** user who withdrew 100 GBP from an ATM in London and my Triodos bank account CSV shows a debit of 117.50 EUR (at a 1.175 EUR/GBP exchange rate) on the same date,
**I want to** tell the matching algorithm the estimated conversion rate so it can find the corresponding EUR transaction in my bank CSV,
**so that** the GBP cash receipt and the EUR bank debit are linked and I do not get duplicate entries (one from the receipt, one from the CSV).

**Acceptance criteria:**

- The matcher detects that the receipt currency (GBP) differs from the account's base currency (EUR).
- The matching TUI presents option "1. Add estimated conversion rate for alternative currency".
- The user enters the from-currency (GBP) and the conversion ratio (1.175).
- The matcher converts the receipt amount (100 GBP * 1.175 = 117.50 EUR) and re-searches the CSV.
- On finding a single match, the receipt JSON is updated with both:
- The original CSV transaction (117.50 EUR from Triodos).
- A foreign-currency asset transaction (100 GBP).

______________________________________________________________________

### US-3.3 — Match when no candidates are found (widen date range)

**As a** user whose receipt is dated 2025-01-15 but my bank posted the transaction on 2025-01-18 (3 days later, outside the default +/- 2 day window),
**I want to** widen the date margin to +/- 5 days and retry,
**so that** the delayed bank posting is found and linked to my receipt.

**Acceptance criteria:**

- The matching TUI presents option "4. Widen the date margin".
- The user enters the additional days (e.g. 3, making total margin 5).
- The matcher re-searches with the wider window.
- The transaction is found and linked.

______________________________________________________________________

### US-3.4 — Match when no candidates are found (widen amount range)

**As a** user whose receipt total is 49.99 EUR but the bank CSV shows 50.00 EUR (rounded differently by the bank),
**I want to** widen the amount tolerance (e.g. to 0.02) and retry,
**so that** the slightly different amount is still matched.

**Acceptance criteria:**

- The matching TUI presents option "5. Widen the amount margin".
- The user enters the widening fraction (e.g. 0.02).
- The matcher re-searches with amount +/- 0.02.
- The rounding-affected transaction is found and linked.

______________________________________________________________________

### US-3.5 — Match when DD-MM and MM-DD date formats are swapped

**As a** user whose receipt has date 05-01-2025 but I accidentally entered it as January 5th instead of May 1st (or vice versa, because the day and month are both \<= 12),
**I want to** matching algorithm to automatically try swapping day and month when no match is found on the original date,
**so that** a common date format mistake does not prevent matching.

**Acceptance criteria:**

- The config option `matching_algo.days_month_swap: true` is set.
- If no match is found on the original date and day \<= 12, the matcher retries with day and month swapped.
- Alternatively, the matching TUI presents option "6. Swap day and month" for manual activation.
- The swap can only be applied as the first modification (before any other adjustments).

______________________________________________________________________

### US-3.6 — Disambiguate when multiple matches are found (2-14 candidates)

**As a** user who buys groceries at the same shop for similar amounts on consecutive days (e.g. 42.17 EUR on Jan 14, 42.17 EUR on Jan 15, 43.00 EUR on Jan 16),
**I want to** see a ranked list of candidate transactions sorted by weighted closeness score and select the correct one from the TUI,
**so that** my receipt is linked to exactly the right bank transaction.

**Acceptance criteria:**

- Candidates are ranked by weighted closeness score: `0.5 * date_diff/5 + 0.3 * amount_diff + 0.2 * time_diff/24`.
- The TUI shows each candidate with date, amount, and score.
- The user selects one by number.
- The selected transaction is linked; the others remain unlinked.

______________________________________________________________________

### US-3.7 — Reduce search scope when too many matches are found (15+)

**As a** user who set the date and amount margins too wide and got 20+ candidate transactions,
**I want to** be prompted to reduce the date margin, amount margin, or check my receipt data,
**so that** the candidate set is small enough to manually review.

**Acceptance criteria:**

- The TUI offers options to: check the receipt, check if transactions are up to date, reduce date margin, reduce amount margin.
- After adjustment, the matcher re-searches with tighter parameters.
- The resulting candidate count is manageable (< 15).

______________________________________________________________________

### US-3.8 — Correct a receipt label during matching

**As a** user who notices the receipt date is wrong while trying to match,
**I want to** select option "2. Check if the receipt is correct" and fix the receipt fields inline,
**so that** I do not have to exit the matching flow, go back to the labeller, fix the receipt, and restart matching.

**Acceptance criteria:**

- The TUI re-opens the receipt label for editing.
- After saving corrections, the matcher retries with the updated receipt data.
- The corrected receipt JSON is persisted.

______________________________________________________________________

### US-3.9 — Match a receipt for a direct asset purchase (e.g. gold)

**As a** user who bought 10 grams of gold at a dealer and paid by bank transfer,
**I want to** match the receipt (denominated in GRAMS of gold) to the EUR bank CSV transaction,
**so that** my gold asset is recorded alongside the EUR debit in a proper double-entry posting.

**Acceptance criteria:**

- The receipt currency is `GRAMS` (or `SILVER`, etc. from `Currency.get_physical()` enum).
- The matching algorithm supports physical assets (GOLD, SILVER, CASH) from `Currency` as a "from_currency" for the alternate currency conversion.
- The journal contains a posting pair: debit `Assets:Gold` / credit `Assets:Bank:Triodos:Checking`.

______________________________________________________________________

### US-3.10 — Skip matching for cash-only receipts

**As a** user who paid for something with cash from my wallet,
**I want to** the matching algorithm to automatically skip receipts that only reference wallet accounts (no CSV),
**so that** I am not prompted to find a nonexistent CSV transaction for a cash purchase.

**Acceptance criteria:**

- Receipts where all `account_transactions` reference accounts without `input_csv_filename` are skipped during matching.
- These receipts are still included in the journal as wallet expenses.

______________________________________________________________________

### US-3.11 — Handle a receipt with withdrawal fees *[NOT YET IMPLEMENTED]*

**As a** user who withdrew 200 GBP from an ATM abroad and my bank charged a 3.50 EUR fee on top of the converted amount (so the CSV shows 200 * 1.17 + 3.50 = 237.50 EUR),
**I want to** specify both the conversion rate and the fee amount during matching,
**so that** the receipt is linked to the full CSV amount and the fee is recorded as a separate `Expenses:BankFees` posting.

**Acceptance criteria:**

- The matching TUI allows entering a fee amount in addition to the conversion rate.
- The matcher searches for the receipt amount * conversion rate + fee.
- The journal posting splits the CSV debit into: the converted amount (to `Assets:Wallet:GBP`) and the fee (to `Expenses:BankFees`).

______________________________________________________________________

### US-3.12 — Handle multiple transactions on the same account in one receipt *[WONTFIX]*

**As a** user who paid for part of a purchase with one card swipe and then a second card swipe on the same account (e.g. the first swipe failed and was retried for a different amount),
**I want to** know the correct workflow for this edge case,
**so that** both CSV debits are tracked without breaking the matching logic.

**Resolution:** This is intentionally not supported. The matching logic relies on the assumption that net amounts per account uniquely identify transactions. Allowing multiple transactions on the same account in a single receipt would break the category-to-account allocation logic.

**Workaround:** Duplicate/annotate the receipt photo and create two separate receipt labels, one for each card swipe amount. Each is then matched independently as its own receipt.

**Acceptance criteria:**

- The system raises a clear error if a receipt has two `AccountTransaction` entries referencing the same account, guiding the user to split the receipt into two labels.
- Currently raises `NotImplementedError("Did not yet support multiple transactions on single account for a receipt.")`.

______________________________________________________________________

### US-3.13 — Handle a foreign-currency receipt with returned items *[NOT YET IMPLEMENTED]*

**As a** user who bought and returned items in GBP on the same receipt (net amount in GBP differs from gross),
**I want to** match the net GBP amount (converted to EUR) to my bank CSV,
**so that** only the net charge appears in my journal.

**Acceptance criteria:**

- The receipt has both `net_bought_items` and `net_returned_items` with GBP account transactions.
- The matcher computes the net GBP amount, converts to EUR, and searches the CSV.
- Currently raises `NotImplementedError("Do not yet know how to handle the scenario of multiple transacted items per receipt for foreign currency withdrawl receipts.")`.

______________________________________________________________________

### US-3.14 — Prevent linking the same CSV transaction to two receipts

**As a** user who accidentally tries to match two different receipts, or two photographs of the same receipt, to the same bank CSV row,
**I want to** the matching algorithm to detect that the CSV transaction is already linked and refuse the duplicate link,
**so that** my journal does not contain two expense postings for the same bank debit.

**Acceptance criteria:**

- Before linking, the matcher checks `receipt_already_contains_csv_transaction`.
- If the CSV transaction hash is already present in any receipt, a `SystemError` is raised.
- The user is informed which receipt already claims this transaction.
- This covers both the case of genuinely different receipts and the case of duplicate photos of the same receipt being labelled separately.

______________________________________________________________________

### US-3.15 — Verify transaction data is up to date *[NOT YET IMPLEMENTED]*

**As a** user who cannot find a match because the bank CSV does not yet contain recent transactions,
**I want to** select option "3. Check if transactions for this account are up to date" and see the latest transaction date in the CSV,
**so that** I know whether I need to download a newer CSV export from my bank.

**Acceptance criteria:**

- The TUI shows the date of the most recent transaction in the CSV for the relevant account.
- Currently raises `NotImplementedError("Did not implement this yet.")`.

______________________________________________________________________

## Step 4: Pipeline Execution

### US-4.1 — Run the full pipeline end-to-end

**As a** user who has configured accounts, defined categories, labelled receipts, and matched them to CSV transactions,
**I want to** run `hledger_preprocessor --run-pipeline --config config.yaml` and have the entire pipeline execute: validate config, check the categorisation, match transactions, preprocess CSVs and receipts, run hledger-flow import, consolidate journals, and generate the balance report and plots,
**so that** I get a complete `all-years.journal` and financial visualisations with a single command.

**Acceptance criteria:**

- `hledger_preprocessor --run-pipeline` exits 0 on success; it replaces the former `start.sh` shell script.
- The working directory is cleared and rebuilt on every run; the import folders and the `.rules` file of every CSV account are written by the pipeline itself.
- The run stops before the import when a bank transaction has no categorisation rule, or several (US-4.6), and says how to open the categorisation screen (US-C.6).
- `all-years.journal` includes all bank transactions and receipt-based transactions.
- The starting position journal (`start_journal_filepath`) is included.
- The balance report (`hledger bal -X EUR`) of the journal is printed.
- Plot SVGs are generated in the output directory.
- `--non-interactive` skips the steps that ask questions (linking receipts by hand, matching cross-currency transfers between own accounts), for tests and CI.

______________________________________________________________________

### US-4.2 — Run the pipeline with randomised/scrambled data for demos

**As a** user who wants to share screenshots or GIFs of my financial visualisations without revealing real financial data,
**I want to** run the pipeline with `--randomize` to scramble account names and amounts,
**so that** the plots show realistic structure but no private information.

**Acceptance criteria:**

- `hledger_plot --randomize` scrambles category names and amounts.
- The Sankey and Treemap plots use scrambled data.
- The scrambled output is deterministic for the same seed (reproducible demos).

______________________________________________________________________

### US-4.3 — Generate hledger rules files for a bank

**As a** user setting up a new bank account,
**I want to** run `hledger_preprocessor --generate-rules` to create `.rules` files that tell hledger-flow how to convert my bank's CSV format into journal entries,
**so that** `hledger-flow import` can process my CSVs without manual rules authoring.

**Acceptance criteria:**

- A `.rules` file is generated per account configuration.
- The rules file maps CSV columns to hledger fields (date, amount, description).
- The rules file includes categorisation logic (if rule-based classification is enabled).
- `--run-pipeline` writes the `.rules` file of every CSV account itself, so a new account needs no separate step.

______________________________________________________________________

### US-4.4 — Optional incremental pipeline runs *[NOT YET IMPLEMENTED]*

**As a** user who runs the pipeline monthly and would like the option to only re-process new bank statements,
**I want to** the pipeline to support a `--only-compute-new-tnx` flag that skips already-processed CSVs,
**so that** the pipeline runs faster when I know nothing has changed.

**Design note:** By default the pipeline always recomputes everything from scratch to verify integrity (this is the hledger principle). The incremental mode is opt-in only, and should use hash proofs to verify that skipped files are truly unchanged.

**Acceptance criteria:**

- Without `--only-compute-new-tnx`, the pipeline recomputes all journals from scratch every run (existing behaviour, unchanged).
- With `--only-compute-new-tnx`, the pipeline tracks processed file hashes and skips CSVs whose hash has not changed.
- The journal output is identical whether run incrementally or from scratch.
- If a hash mismatch is detected (file changed), the pipeline re-processes that file and warns the user.

______________________________________________________________________

### US-4.5 — Include opening balances from a starting journal

**As a** user starting bookkeeping mid-year with existing account balances,
**I want to** provide a `start_journal_filepath` that contains my opening balances (e.g. 1000 EUR in checking),
**so that** the `all-years.journal` reflects my correct total balances, not just the delta from imported CSVs.

**Acceptance criteria:**

- The starting journal is appended as an `include` directive in `all-years.journal`.
- `hledger bal` shows the correct total balances including the opening position.

______________________________________________________________________

### US-4.6 — Detect uncategorised transactions before interactive matching

**As a** user running the pipeline (`--run-pipeline`),
**I want to** uncategorised bank CSV transactions to be detected and reported immediately — before the interactive matching step — via a dedicated `--check-categorisation` flag,
**so that** I don't waste time on manual receipt-to-CSV or CSV-to-CSV matching only to discover a categorisation error afterwards.

**Acceptance criteria:**

- `--run-pipeline` runs the check right after config validation, before transaction matching; `hledger_preprocessor --check-categorisation` runs the same check on its own.
- The check loads all bank CSV transactions and runs the rule-based classifier on each one (dry-run — no file output).
- If any transaction matches no rule (`UncategorisedTransactionError`) or several rules (`MultipleMatchError`, US-C.5), the check collects ALL such errors and prints them as a single summary, then exits non-zero.
- Receipt-based `AccountTransaction`s are NOT checked (their category comes from the TUI label and is always present).
- The check is fast: it only loads CSVs and runs classification — no file I/O or directory creation.

______________________________________________________________________

### US-4.7 — Report unmatched transactions before interactive matching

**As a** user running the pipeline (`--run-pipeline`),
**I want to** a clear summary of which receipt transactions are still unlinked to their CSV counterpart — shown immediately before the interactive matching step — via a dedicated `--check-matching` flag, and — if unlabelled receipt images exist — a hint that the missing match may be in one of them,
**so that** I see the full picture of what still needs matching before I enter the interactive flow, and I am reminded to label remaining receipt images if the missing counterpart might be there.

**Acceptance criteria:**

- `--run-pipeline` runs the check right after the categorisation check (US-4.6), before transaction matching; `hledger_preprocessor --check-matching` runs the same check on its own.
- The check loads all labelled receipts and all bank CSV transactions, then reports which receipt AccountTransactions have no linked CSV transaction (listing date, amount, currency, and account for each).
- If unlabelled receipt images exist (images in `receipt_images_input_dir` without a corresponding label in `receipt_labels_dir`), a note is printed: "N receipt image(s) have no labels yet. The missing match may be in one of them. Run `--tui-label-receipts` to label them."
- The check is informational only — it does not block the pipeline (exits 0). The user proceeds into `--match-transactions` knowing what to expect.
- Unmatched CSV-to-CSV transactions (e.g. a Triodos deposit into Kraken that has no matching Kraken row yet) are also listed.

______________________________________________________________________

### US-4.8 — Auto-check receipt matching after TUI labelling *[NOT YET IMPLEMENTED]*

**As a** user who just finished labelling a receipt in the TUI,
**I want to** the system to automatically check whether the newly labelled receipt matches any CSV transaction as soon as I answer "no" to "want to add more accounts?",
**so that** I get immediate feedback on whether the receipt links to a bank transaction, without having to run the full pipeline again.

**Design note:** Deferred — TUI changes are complex and should be done one at a time. The US-4.7 implementation should be designed so this can be added later without restructuring.

**Acceptance criteria:**

- After the TUI label is saved, the batch-matching algorithm runs for that single receipt against all loaded CSV transactions.
- If exactly one match is found, the link is created automatically and the user is informed.
- If zero or multiple matches are found, the user is informed but the pipeline continues (no blocking error).

______________________________________________________________________

## Step 5: Visualisation

### US-5.1 — Generate a Sankey diagram of money flows

**As a** user who wants to see where my money goes at a glance,
**I want to** generate an interactive Sankey diagram showing flows from income sources through accounts to expense categories,
**so that** I can visually understand my spending patterns.

**Acceptance criteria:**

- The Sankey diagram is generated from the `all-years.journal`.
- Left nodes = income sources / assets; right nodes = expense categories.
- Flow widths are proportional to amounts.
- The diagram is interactive (Plotly: hover shows amounts, links are clickable).

______________________________________________________________________

### US-5.2 — Generate a Treemap of spending by category

**As a** user who wants to see which expense categories dominate my spending,
**I want to** generate a Treemap where each rectangle's size represents the amount spent in that category,
**so that** I can immediately see that e.g. 40% goes to rent, 25% to groceries, etc.

**Acceptance criteria:**

- The Treemap is generated from the `all-years.journal`.
- Categories are nested (e.g. `Expenses > Groceries > Ekoplaza`).
- Rectangle size = amount; colour = category group.
- Hover shows exact amount and percentage.

______________________________________________________________________

### US-5.3 — Launch an interactive Dash dashboard

**As a** user who wants to explore my financial data interactively,
**I want to** launch a local Dash web dashboard that shows both the Sankey diagram and the Treemap in a browser,
**so that** I can zoom, filter, and interact with the visualisations.

**Acceptance criteria:**

- Running `hledger_plot` opens a browser tab at `localhost`.
- The dashboard shows both Sankey and Treemap plots.
- The `SKIP_DASH=true` environment variable disables the dashboard (for headless/test environments).

______________________________________________________________________

### US-5.4 — Filter visualisations by time period

**As a** user who wants to see my spending for just the last quarter,
**I want to** select a time period from the dashboard dropdown to filter the Sankey and Treemap plots,
**so that** the Sankey and Treemap only show transactions within that period.

**Acceptance criteria:**

- The dashboard has a period dropdown with all available months plus "All Time".
- Only transactions within the selected period are included in the plots.
- Changing the dropdown re-runs the pipeline and updates all plots.

______________________________________________________________________

### US-5.5 — Generate monthly/quarterly/yearly reports *[NOT YET IMPLEMENTED]*

**As a** user who wants to track spending trends over time,
**I want to** generate comparative reports (e.g. monthly spending per category for the last 6 months),
**so that** I can see whether my spending in each category is increasing or decreasing.

**Acceptance criteria:**

- Reports show spending per category per time period.
- Time periods: monthly (last 6 months), quarterly (last year), yearly (last 5 years).
- Reports show expenses as a percentage of income.

______________________________________________________________________

### US-5.6 — Calculate personal inflation rate *[NOT YET IMPLEMENTED]*

**As a** user tracking spending over multiple years,
**I want to** calculate my personal inflation rate (percentage increase in expenses per year, broken down by category),
**so that** I can see which costs are rising fastest in my own life.

**Acceptance criteria:**

- The tool compares total expenses (and per-category expenses) year over year.
- Output shows percentage change per category per year.
- Categories with insufficient data are excluded.

______________________________________________________________________

### US-5.7 — Show a correlation matrix of combined-account payments *[NOT YET IMPLEMENTED]*

**As a** user who sometimes pays with split payments (e.g. part card, part cash),
**I want to** see an N x N correlation matrix showing which accounts were used together in combined payments and how much was spent from each,
**so that** I can understand my payment patterns across accounts.

**Acceptance criteria:**

- The matrix is N x N where N = number of accounts (bank accounts + wallets).
- Each cell (i, j) shows the total amount where account i and account j were both used on the same receipt.
- Amounts are shown in their respective currencies.
- A fractional matrix variant shows the percentage of total spending per account (e.g. "for receipts involving both Triodos and Wallet, 65% came from Triodos and 35% from Wallet").
- Diagonal cells show the total spent from each account across all receipts (including single-account payments).

______________________________________________________________________

### US-5.8 — Drill down from treemap to time-series chart

**As a** user who wants to understand the spending pattern within a single category over time,
**I want to** click a treemap cell while in drill-down mode and see a time-series chart showing individual transactions, cumulative total, and period aggregations for that category,
**so that** I can spot trends, outliers, and seasonal patterns within a category.

**Acceptance criteria:**

- A "Drill-down Mode" toggle button activates click-to-drill behaviour.
- Clicking a treemap cell replaces the overview with a time-series chart for the selected account prefix.
- The chart shows one bar per transaction coloured by subcategory, a cumulative line on the secondary y-axis, and disconnected horizontal segments for weekly, monthly, and yearly totals.
- A monthly average line and per-year monthly average segments are shown.
- A "Back to Overview" button returns to the treemap view.
- The x-axis is a linear date timeline with at most 30 tick labels.
- Signed amounts are preserved (asset outflows appear negative).

______________________________________________________________________

### US-5.9 — Sticky toolbar with keyboard shortcuts

**As a** user who scrolls through large dashboards with many plots,
**I want to** the toolbar (title, period selector, drill-down button, back button) to stay fixed at the top of the viewport, and keyboard shortcuts to toggle drill-down mode and go back,
**so that** I can always access controls without scrolling back to the top.

**Acceptance criteria:**

- The toolbar uses `position: sticky; top: 0` and stays visible while scrolling.
- Pressing `d` toggles drill-down mode on/off.
- Pressing `Escape` clicks the "Back to Overview" button when it is visible.
- Keyboard shortcuts are ignored when typing in input fields, textareas, or the dropdown search box.

______________________________________________________________________

### US-5.10 — Select period granularity (weekly / monthly / yearly)

**As a** user who wants to view my finances at different time scales,
**I want to** choose between weekly, monthly, and yearly granularity, and have the period dropdown update accordingly,
**so that** I can view a single week, a single month, or an entire year of data.

**Acceptance criteria:**

- Three granularity buttons (Weekly, Monthly, Yearly) appear in the toolbar.
- Clicking a granularity button updates the period dropdown options to show weeks, months, or years respectively.
- "All Time" is always available regardless of granularity.
- Weekly periods show ISO week boundaries (Monday to Sunday).
- Yearly periods use a whole-year date range (`YYYY/1/1 to YYYY+1/1/1`).

______________________________________________________________________

### US-5.11 — Hierarchical legend with group toggle in drill-down *[IN PROGRESS]*

**As a** user who drills down into a category with many subcategories,
**I want to** the legend to group subcategories hierarchically (e.g. all `groceries:*` entries under a "groceries" header) and let me toggle an entire group with a double-click while still toggling individual items with a single click,
**so that** I can quickly hide or show groups of related subcategories without clicking each one individually.

**Acceptance criteria:**

- Subcategory bars are grouped by their first hierarchy segment (e.g. `groceries:lidl` and `groceries:jumbo` share group `groceries`).
- A group header is only shown when the group contains at least 2 children.
- Single-click toggles one trace; double-click toggles the entire group.
- Lines (totals, averages, cumulative) appear in a separate legend on the left; subcategories appear on the right.
- Totals and Averages are each a group on the left legend with their own group toggle.
- Categories at the same tree level are sorted together so the legend reads as a coherent hierarchy, not interleaved alphabetically.

______________________________________________________________________

### US-5.12 — See what each event or project cost

**As a** user who tagged purchases with events and projects (US-T.3),
**I want to** see a chart with the total cost per tag, and narrow the whole dashboard down to one tag,
**so that** I see what the week by the sea or the garden shed cost, and where that money went.

**Acceptance criteria:**

- The dashboard shows a "Cost per tag" bar chart with one bar per tag of the journal.
- A click on a bar, or the "Tag" dropdown at the top right, makes every chart show only the transactions with that tag; "All transactions" shows everything again.
- Tags come from the journal (US-T.5); a tag that has `rules` in `tags.yaml` also counts every transaction that matches a rule (for example every payment from one account during the days of an event).
- In the drill-down (US-5.8), "Stack" piles the transactions of every week or month into one column, keeping the zoom.

______________________________________________________________________

### US-5.13 — Show only what others can see

**As a** user who wants to know how much of my spending leaves a trail,
**I want to** switch the whole dashboard between all transactions, the traceable ones and the untraceable ones,
**so that** I see which part of my money others (a bank, a card issuer, an exchange) can follow.

**Acceptance criteria:**

- A "Seen by others" switch at the top right has three settings: Both, Traceable and Untraceable; every chart then shows only those transactions.
- A transaction is traceable when one of its accounts is: by default the accounts that come from a bank CSV. `traceability.yaml` in the finance root can say it per account, also for a period, and for single transactions (US-T.4).
- What was said for a receipt or a line of the tag backlog (`traceable:yes` or `traceable:no` in the journal) wins over the account rules.
- The switch works together with the tag selection (US-5.12) and in the drill-down.

______________________________________________________________________

## Transaction Classification

### US-C.1 — Classify transactions using rule-based logic

**As a** user who prefers deterministic, explainable transaction classification,
**I want to** define pattern-matching rules (e.g. "if description contains 'Ekoplaza', classify as `groceries:ekoplaza`"),
**so that** recurring transactions are automatically categorised without AI.

**Acceptance criteria:**

- Rule-based classification checks the payee, description, counter account, own account, amount and date of a transaction.
- Classification is case-insensitive unless a condition says otherwise.
- Rules are data (`categorisation_rules.yaml` in the finance root), never Python.
- Every transaction must satisfy exactly one rule; the order of the rules never matters (US-C.5).
- Uncategorised transactions are categorised on the categorisation screen (US-C.6).

______________________________________________________________________

### US-C.5 — One rule per transaction, in any order

**As a** user with hundreds of categorisation rules,
**I want to** have every bank transaction satisfy exactly one rule, whatever the order of the rules,
**so that** a transaction never changes category because a rule moved, and an ambiguity is an error I see instead of a silent first-match.

**Acceptance criteria:**

- All rules are evaluated on every transaction; a transaction matching no rule raises `UncategorisedTransactionError`, one matching several raises `MultipleMatchError` naming the rules (issue #25).
- Two rules with the same category still count as a conflict.
- `--check-categorisation` and the pipeline pre-flight report both kinds for every row of every CSV.
- A rule can carry `unless` groups: it does not fire when such a group holds completely, which is how one rule is made to win over a broader one.
- An old `private_logic.py` converts into the rules file with every classification kept (the converter verifies it row by row).

______________________________________________________________________

### US-C.6 — Categorise uncategorised transactions on a screen of their own

**As a** user with uncategorised bank transactions,
**I want to** go through them on one screen, group by group (same payee, else description, else counter account), each with a draft rule and a category field,
**so that** one Enter per group adds a rule and I never write Python.

**Acceptance criteria:**

- `hledger_preprocessor --categorise-transactions` (`-q`) opens the screen; largest groups first.
- The draft rule is probed against every row of the root while typing; a draft that also matches a row another rule covers cannot be saved as it is: `Alt+w` narrows those rules with an `unless` so the draft wins, `Alt+y` gives the draft the `unless` so it yields.
- Categories are chosen from `categories.yaml` with filtering; `Tab` completes the typed text to what the matching categories share (then walks the matches); the category tree (`Alt+n`) creates new ones.
- Each saved rule is written to `categorisation_rules.yaml` at once; `Esc` quits at any time.
- The best AI suggestion is prefilled when a model is trained (US-C.2); `Alt+a`, `Alt+b`, ... take the first, second, ... suggestion.
- `Alt+f` and `Alt+o` change the field and the kind of comparison of the draft; `Alt+s` skips a group (it comes back at the end), `Alt+p` goes back to the previous group.

______________________________________________________________________

### US-C.7 — A local model drafts the rules of a new CSV

**As a** user starting the bookkeeping of a new account or finance root,
**I want to** have a locally trained model propose the category of every uncategorised group, and let a root without rules borrow the model of my own root,
**so that** categorising a new CSV is confirming drafts instead of deciding from scratch.

**Acceptance criteria:**

- `csv-linear` is part of hledger-ai's catalogue, `--train`, `--status`, `--models` and dataset registry, and runs on any laptop (no GPU, no network).
- `draft_rules()` turns every uncategorised group into a rule with the model's ranked categories and the probe result against the store.
- `ai: transaction_model_root` in `config.yaml` makes a root use another root's model.
- The AI column of the preprocessed CSVs holds the model's top category.

______________________________________________________________________

### US-C.8 — Split a group of payments that needs more than one rule

**As a** user whose bank lists unlike payments under one name (two cards of the same card company, a payment service that many shops use),
**I want to** break such a group into parts on the categorisation screen and give each part its own category,
**so that** I do not have to rewrite the draft rule by hand to tell the payments apart.

**Acceptance criteria:**

- `Alt+x` on the categorisation screen (US-C.6) splits the current group: first by a word that only some of its rows share; pressed again, into one part per transaction; pressed again, back into the whole group.
- Each part shows its own extra conditions under the draft rule; saving it adds a rule that takes exactly that part.
- After a part is saved, the screen stays on what is left of the group, split the same way.
- The rules stay one rule per transaction (US-C.5): the rule of a part never takes the rows of the other parts.

______________________________________________________________________

### US-C.2 — Classify transactions using a self-hosted AI

**As a** user who wants AI-assisted classification without sending data to the cloud,
**I want to** use a model that runs on my own computer to suggest categories for bank CSV transactions,
**so that** my financial data stays private while still getting smart suggestions.

**Acceptance criteria:**

- The AI model (`csv-linear`, hledger-ai) runs locally: no network calls, no GPU.
- Its top category is stored alongside the rule-based classification, in the AI column of the preprocessed CSVs.
- The user can accept or override AI suggestions: on the categorisation screen (US-C.6) the best one is prefilled and the next ones are one key away.
- Only a rule decides what the journal books: the AI never categorises a transaction by itself.
- Without hledger-ai or without a trained model, classification is rule-based only, as before.
- Multiple AI models can be configured and compared. *[NOT YET IMPLEMENTED]*

______________________________________________________________________

### US-C.3 — Train a classification model on my own categorised data

**As a** user who has manually categorised hundreds of transactions over time,
**I want to** use my categorised transaction history as training data for a classification model of my own,
**so that** the AI suggestions become increasingly accurate for my personal spending patterns.

**Acceptance criteria:**

- A training dataset is generated from previously classified transactions (every bank row the rule store categorises, label = its rule's target).
- The model (`csv-linear`, hledger-ai) is stored locally in the root's private AI folder (US-AI.3).
- `--train` retrains when the rules or rows changed (dataset hash) and does nothing otherwise.
- Accuracy on unseen transactions is measured on time-ordered folds against the most-frequent-category baseline and shown by `--status` (US-AI.2).

______________________________________________________________________

### US-C.4 — Classify receipt images by category using AI

**As a** user who wants receipts auto-categorised from the photo,
**I want to** use a model that predicts the receipt category (e.g. "groceries", "repairs") from the photo,
**so that** the category field is pre-filled before I start manual labelling.

**Acceptance criteria:**

- The model takes the receipt image (the text an OCR engine reads from it) and returns ranked categories, each with a confidence.
- The best one is filled in on the category question and the others are shown as AI suggestions in the labelling TUI (US-2b.6, US-2b.11).
- The model runs locally (self-hosted) and is trained on my own labelled receipts (US-AI.1).
- It is used only when it beats always guessing the most frequent category on receipts it has not seen (US-AI.2).
- The category is predicted from the picture alone, without reading its text. *[NOT YET IMPLEMENTED]*

______________________________________________________________________

## Private AI

### US-AI.1 — Train suggestion models on my own labelled receipts

**As a** user who has labelled a number of receipts by hand,
**I want to** train the suggestion models on my own labels with one command,
**so that** the next receipts start with suggestions that know my shops, my categories and my accounts.

**Acceptance criteria:**

- `hledger_preprocessor --train --config config.yaml` trains every model that is out of date, and does nothing for a model whose labels, version and settings did not change.
- `--train <names>` limits training to the named models (e.g. `rapidocr-linear`) and strategies (e.g. `ST-1`); `--force-retrain` trains even when a model is up to date.
- Each kind of suggestion uses the cheapest model that is good enough: frequency tables built from the labels (seconds) or small classifiers trained on a CPU (minutes); fine-tuned models are optional.
- The same command trains the bank transaction model `csv-linear` from the categorisation rules (US-C.3).
- Training prints, per model, how often it was right on receipts it was not trained on (US-AI.2).
- Photos that are placeholders of a restored backup are left out, and the command says how many there are (US-B.4).

______________________________________________________________________

### US-AI.2 — See how well each model does before trusting it

**As a** user who wants to know whether a suggestion model is any good,
**I want to** see, per model and per kind of suggestion, how often it was right on receipts it had never seen,
**so that** I know what to expect, and a model that is no better than a simple guess is not used at all.

**Acceptance criteria:**

- Accuracy is measured on receipts that are newer than every receipt the model was trained on (time-ordered folds, four by default).
- Every result is compared with a baseline: the most frequent value. A model that does not beat it is not used for that field.
- An empty subtotal counts as the answer "nothing", for the model and for the baseline alike, so the numbers are honest for questions that are often left empty.
- `python -m hledger_ai --config config.yaml --status` shows a table with the models as rows and the kinds of suggestion as columns: how far training is, how many receipts were read, and the accuracy on unseen receipts (`--once` prints it once).
- `python -m hledger_ai --config config.yaml --models` lists every model with what it needs (memory, disk, a GPU or not) next to what this computer has; `--select` picks the models to use.

______________________________________________________________________

### US-AI.3 — The models stay on my computer, one set per finance root

**As a** privacy-conscious user, possibly keeping more than one set of books,
**I want to** keep the models, what they read from my photos and my corrections on my own computer, apart for each finance root,
**so that** nothing learned from my receipts leaves the machine or leaks into another set of books.

**Acceptance criteria:**

- All training and suggesting runs locally; a model runtime that is not on this machine is refused.
- Each finance root has its own folder `~/.hledger-ai/<root name>-<hash of its path>/` with its models, the text read from its photos, the history of its datasets and its corrections; the folder is readable by its owner only.
- A demo or test root therefore never loads models trained on real receipts.
- A dataset with private labels is marked private (orange in `--status`) and a model trained on it is never exported; `--public-only` trains on the public dataset alone.
- A root can borrow the bank transaction model of another root on the same machine (`ai: transaction_model_root`, US-C.7).
- The trained models are not in a backup (US-B.1): `--train` makes them again.

______________________________________________________________________

### US-AI.4 — My corrections make the next training better

**As a** user who corrects a wrong suggestion while labelling,
**I want to** have every correction remembered and used at the next training,
**so that** the models learn most from the receipts they got wrong.

**Acceptance criteria:**

- When a receipt is finished, every first suggestion the user did not keep is logged with the suggested and the accepted value (`corrections.jsonl` in the AI folder of the finance root, US-AI.3).
- At the next `--train` (US-AI.1), receipts with a logged correction weigh more than the others.
- Emptying a guessed optional amount (a subtotal the receipt does not print) is logged as a correction too.

______________________________________________________________________

### US-AI.5 — Read new receipts in the background, only on mains power

**As a** user who adds new receipt photos on a laptop,
**I want to** have the slow reading of new photos done ahead of labelling, in the background, without draining the battery,
**so that** suggestions are ready the moment I start labelling, and the laptop stays usable meanwhile.

**Acceptance criteria:**

- `python -m hledger_ai --config config.yaml --infer` reads the photos of the receipts that have no label yet and keeps what it read, so the labeller does not have to wait for it.
- It waits while the laptop runs on battery (`--on-battery` reads anyway) and runs at the lowest priority.
- A photo that was read is never read again, so the job can be stopped, or the machine rebooted, at any time.
- `--install-service` writes systemd user units that train and read after every boot and every six hours; switching them on is left to the user.
- Placeholder photos of a restored backup are skipped (US-B.4).

______________________________________________________________________

## Tags and Traceability

### US-T.1 — Describe events and projects

**As a** user who wants to know what a holiday or a building project cost, across all categories,
**I want to** describe each event and project once, with a name and, for an event, its first and last day,
**so that** the program can offer the right tag at the right moment and draw an event over its days.

**Acceptance criteria:**

- `tags.yaml` in the finance root holds one entry per tag; every key is optional: `description`, `short` (a short name), `from` and `to` (the days of an event).
- A tag with days is an event; one without is a project or any other tag.
- Tags are lower case with `-` between the words; whatever is typed is brought to that form ("Seaside trip" becomes `seaside-trip`).
- The screens keep the file up too: an event or tag made in the tag backlog (US-T.3) is added to it, keeping what the file holds, comments included.
- A tag may carry `rules` (for example an account between two dates): the dashboard counts the transactions that match as well (US-5.12).
- The words `traceable` and `untraceable` are reserved (US-T.4).

______________________________________________________________________

### US-T.2 — Go through everything that is labelled already

**As a** user with years of labelled receipts and categorised bank payments that have no tags yet,
**I want to** go through every purchase in one list, oldest first, where one key puts a line in an event, tags it or marks it,
**so that** I can catch up on tags and events without opening receipts one by one.

**Acceptance criteria:**

- `hledger_preprocessor --tag-backlog --config config.yaml` opens the screen: the column names, the list and one line of keys, nothing else.
- One line per purchase: a receipt, a bank row, or a receipt paid by card together with its bank row (found by account, day and amount), so a purchase is tagged once.
- A line reads: date, event, bookkeeping category, tags, amount, then an icon each for "comes from a bank statement", "others can see it" and "has a receipt photo", then the description.
- `e` event (US-T.3), `t` tags, `f` followable (US-T.4), `c` category (US-T.6), `r` edit the receipt (US-T.7), `Enter` shows the receipt photo, `q` quits.
- `t` opens a window with "new tag" and the known tags with how many lines have each; typing filters them, `Enter` puts the tag on the line or takes it off, `Delete` twice deletes a tag everywhere.
- `Ctrl+F` searches the selected column in a bar above the list (`*` stands for anything, several words must all match); `Alt+Left/Right` select a column and `Shift+Left/Right` make it narrower or wider, which is remembered.
- Every change is written when it is made: the tags of a receipt into its label, those of a bank row without receipt into `transaction_tags.yaml` in the finance root.

______________________________________________________________________

### US-T.3 — Put purchases in an event

**As a** user back from a week away, with its receipts and card payments spread over the list,
**I want to** put each purchase of the trip in the trip's event with two keys, and make the event on the spot when it does not exist yet,
**so that** the event holds everything it cost, also what was bought before or after its days.

**Acceptance criteria:**

- Each event of `tags.yaml` is drawn as a bar over the lines of its days, with its name; a line that is in the event has a short twig to the bar.
- `e` opens a window with the events whose days hold the line's date on top, then "new event", then the other events: `e` `Enter` puts the line in the event of its days.
- `e` on a line that is in an event takes it out again.
- "New event" asks a name and the first and last day (they start as the line's date) in a form under the list, adds the event to `tags.yaml` and puts the line in it; while the form is open the list can still be scrolled, to look up the last purchase of the event.
- A line can be put in an event whatever its date; outside the event's days it shows the twig and the event's name.
- From that window an event can be given another name or other days (its lines follow) or be deleted (its lines are taken out of it).

______________________________________________________________________

### US-T.4 — Say whether others can see a payment

**As a** user who wants to know which part of my spending a bank, a card issuer or an insurer could follow,
**I want to** mark each purchase as followable or not, starting from sensible defaults,
**so that** I can look at the traceable and the untraceable part of my spending separately (US-5.13).

**Acceptance criteria:**

- By default a payment from an account with a bank CSV is followable and a cash payment is not.
- `f` in the tag backlog (US-T.2) turns the mark of a line on or off; an eye on the line shows what holds for it.
- While labelling, the tags `traceable` and `untraceable` (US-2b.14) say it for one receipt.
- `traceability.yaml` in the finance root can say it per account, also for a period (a later rule wins), and for single transactions (these win over everything).
- A receipt paid partly by card and partly in cash counts as followable: the card payment ties the purchase to me.
- In the journal, what was said for a receipt or a line becomes the tag `traceable:yes` or `traceable:no`.

______________________________________________________________________

### US-T.5 — Tags reach the journal and the reports

**As a** user who tagged receipts and bank payments,
**I want to** find the tags in the hledger journal after the next pipeline run,
**so that** hledger and the dashboard can add up what each event or project cost.

**Acceptance criteria:**

- A tagged purchase carries hledger tags in its journal entry (`; garden-shed:, seaside-trip:`), so `hledger bal tag:garden-shed` shows what the project cost.
- The tags of a receipt paid by card reach the bank row of that payment: the row of the same account, day and amount, when no other row or receipt shares them.
- The tags of bank rows without a receipt come from `transaction_tags.yaml`.
- An event is stored and booked like a tag.
- `traceable:yes` or `traceable:no` goes along when it was said for the purchase (US-T.4).
- Two photos of one receipt that were labelled separately are booked once.

______________________________________________________________________

### US-T.6 — Change a category from the backlog

**As a** user who sees a wrongly categorised line while going through the backlog,
**I want to** give the line another bookkeeping category right there,
**so that** I do not have to leave the list, find the rule or the receipt, and come back.

**Acceptance criteria:**

- `c` opens a window with the categories of `categories.yaml`; typing filters them, and what matches nothing can be made as a new category.
- For a cash receipt, the category in its label changes.
- For a bank row (also the row of a card receipt), the rule of `categorisation_rules.yaml` that books it changes. When that rule books other lines too, a second window asks "This line only" (the line gets a rule of its own and the old rule no longer fires for it) or "All N lines its rule books".
- A line without a rule gets a rule of its own; a line that several rules match is left to the categorisation screen (US-C.6).
- The rules stay one rule per transaction (US-C.5).

______________________________________________________________________

### US-T.7 — Edit a receipt from the backlog

**As a** user who notices a wrong amount or shop on a line of the backlog,
**I want to** open the receipt of that line in the labeller with one key,
**so that** I correct the label and am back in the list where I was.

**Acceptance criteria:**

- `r` on a line with a receipt opens the labeller for that receipt, filled in as it is (the same as `--edit-receipt PHOTO`, US-2b.7), in the same terminal.
- When the labeller ends, the list comes back and is read again.
- `Ctrl+C` in the labeller ends only the labeller.
- `Enter` on a line with a receipt opens its photo; `Esc` closes it.

______________________________________________________________________

### US-T.8 — The backlog is on screen at once

**As a** user with a few thousand lines who opens the backlog several times a day,
**I want to** have the screen there immediately, and use it while the rest loads,
**so that** starting it never costs me a wait of many seconds.

**Acceptance criteria:**

- The page as it was left is painted before the program has loaded; the list as it was read last time takes over within about a second, and keys typed meanwhile are kept.
- The receipts, bank CSVs and rules are read again by another process, and only when one of them changed; what it finds comes into the list while it is in use, with the cursor staying on its line.
- The very first start has nothing to show yet and says `Reading the receipts and bank rows…` until the list is there.
- Moving, `e`, `t`, `f` and typing a search answer at once on a few thousand lines.
- The line the cursor was on, the selected column and the column widths come back at the next start.

______________________________________________________________________

## Backup and Restore

### US-B.1 — Encrypted backup of my books

**As a** user whose bookkeeping (labels, rules, tags) took years to build and lives on one laptop,
**I want to** write an encrypted snapshot of my finance root to a backup repository with one command,
**so that** I can store it anywhere, also on a server I do not control, without anybody being able to read it.

**Acceptance criteria:**

- `hledger_preprocessor --backup --config config.yaml` asks for the backup passphrase and writes one snapshot file `users/<user>/<UTC time>.tar.gz.age` in the backup repository (`backup: repo:` in `config.yaml`, or `--backup-repo`). In a git repository the snapshot is committed, and `--push` also pushes it; a plain folder works too.
- Every file of the finance root that cannot be made again goes in: the config, categories, categorisation rules, tags, bank CSVs, opening journals, receipt labels, and how each photo was rotated and cropped. The working folder and the plots are left out, and `backup: exclude:` leaves out more.
- Photos are too big to copy: each one is listed with its path, size and SHA-256 (US-B.5).
- The snapshot is a standard age file encrypted with the passphrase (US-B.6); the passphrase is asked at the terminal and never printed, logged or stored.
- A first passphrase has at least 16 characters and is typed twice. Later, the passphrase must open the latest snapshot or nothing is written, so a typo cannot make a snapshot nobody can open.
- The snapshot is read back and decrypted before the backup says it is done; when nothing changed since the latest snapshot, no new one is written.
- The backup prints how many files go in, how many photos are listed, and everything it left out with the reason.

______________________________________________________________________

### US-B.2 — Several people in one backup repository

**As a** user who keeps my own books and helps relatives with theirs,
**I want to** keep the backups of several people in one private repository, each with their own passphrase and versions,
**so that** we share one place to push to, and nobody can read anybody else's books.

**Acceptance criteria:**

- Each user has a folder `users/<user>/` with their snapshots; the newest is the last by name, older versions stay, and a snapshot is never changed after it is written.
- Each user has their own passphrase; one user cannot open another's snapshots.
- `hledger_preprocessor --list-backups` shows the users and the versions of each with time and size, without asking for a passphrase.
- The user comes from `--backup-user` or `backup: user:` in `config.yaml`; a repository with one user needs no name. A name is 1 to 32 lower-case letters, digits, `-` or `_`.
- Two users pushing to the same repository never conflict: a push first fetches the snapshots of the others.
- If the repository leaks, a snapshot shows only the user's name, when it was made and how big it is.

______________________________________________________________________

### US-B.3 — Restore on a new laptop with one passphrase

**As a** user whose laptop is gone, with a new one months later and one passphrase I still remember,
**I want to** get my newest snapshot back as my finance root with one command,
**so that** I add the newest statement of my bank and work on from where I was.

**Acceptance criteria:**

- `hledger_preprocessor --restore --backup-repo <folder>` needs no config (it is in the snapshot); it asks for the passphrase and restores the newest version, or the one `--backup-version` names.
- It restores into the folder the backup was made of, or into `--restore-to`. That folder must be empty or not exist: a restore never writes over files, and on an error no folder is left behind.
- Restored into another folder (another user name, another disk), the path of the old folder is rewritten in the config, the labels and the photo metadata; the bank's own files are never changed.
- A snapshot that somebody changed, or renamed to pass for a newer one or for another user's, is refused, not half restored.
- The restored root works as it is: the config loads, the labelled receipts are found, the pipeline runs (US-4.1).
- The restored folder is readable by its owner only.

______________________________________________________________________

### US-B.4 — Work on while the photos are still missing

**As a** user who restored my books but has not found the receipt photos yet,
**I want to** use the finance root without them,
**so that** I can add new bank statements and run the pipeline today, and bring the photos back later.

**Acceptance criteria:**

- Where a photo was, the restore puts a placeholder: a small picture that every image program opens, that reads "Photo not restored yet" and carries inside it the SHA-256 and size of the photo it stands for.
- A receipt that has its label needs no photo: it is found and booked as before.
- A receipt without a label waits: while its photo is a placeholder it is left out of rotating, cropping, grouping and labelling, and the program says how many wait and how to get them back.
- Placeholders are not learned from: training and background reading leave them out, and `--train` says how many photos are still placeholders (US-AI.1).
- A backup made while some photos are still placeholders lists them as the photos they stand for: nothing is forgotten between a restore and the next backup.

______________________________________________________________________

### US-B.5 — Put the photos back from a phone or another disk

**As a** user who restored my books and found the receipt photos again on a phone or an old disk, under other names,
**I want to** point the program at those folders and have every photo put back where its receipt expects it,
**so that** I do not have to match hundreds of photos to receipts by hand.

**Acceptance criteria:**

- `hledger_preprocessor --relink-images <folder> [<folder> ...] --config config.yaml` searches the folders through all subfolders, whatever the files are called, and recognises each photo by its SHA-256.
- The searched folders are never changed. Only files of a size that a missing photo has are read, so a folder full of other photos and videos is gone through quickly.
- Originals, rotated and cropped photos are found the same way. From an original alone, its rotated and cropped photos are made again with the angle and corners the backup holds.
- The result says how many photos are back, how many of the re-made ones have the same bytes as before, and what is still a placeholder, per kind; it can be run again with other folders.
- A photo that was edited or saved again has other bytes and is not recognised.

______________________________________________________________________

### US-B.6 — Open a snapshot without the program

**As a** user who wants my backup to outlive this program,
**I want to** have every snapshot in a standard format that other tools open,
**so that** I can get my files back with nothing but my passphrase and two common tools.

**Acceptance criteria:**

- A snapshot is a compressed tar archive, encrypted as an age file with a passphrase: `age --decrypt <snapshot> | tar -xz` opens it without hledger-preprocessor.
- Inside are `manifest.json` (what is in the snapshot, the listed photos with their hashes, what was left out) and the files themselves under `root/`.
- The first backup puts a `README.md` in the repository that says how to restore, also by hand.
- Only symmetric cryptography is used (the key is made from the passphrase), so there is no public-key step for a quantum computer to break.
- The passphrase is the only secret: there is no key file to keep or lose, and no way to reset the passphrase.

______________________________________________________________________

## Cross-cutting Concerns

### US-X.1 — Privacy: no data leaves my machine

**As a** privacy-conscious user,
**I want to** all AI models (receipt OCR, transaction classification, receipt categorisation) to run entirely on my local machine,
**so that** my financial data, receipt images, and bank statements are never sent to any external service.

**Acceptance criteria:**

- No network calls are made during any pipeline step.
- AI models are downloaded once and cached locally.
- The tool works fully offline after initial model download.

______________________________________________________________________

### US-X.2 — Reproducible pipeline output

**As a** user who wants to verify my bookkeeping,
**I want to** running the full pipeline on the same inputs to always produce the exact same journal output,
**so that** I can audit and diff my financial records.

**Acceptance criteria:**

- The working directory is cleared at the start of each run.
- Transaction hashes are deterministic.
- Journal file content is identical across runs with the same input.

______________________________________________________________________

### US-X.3 — Multi-bank, multi-currency support

**As a** user with a EUR bank account (Triodos), a USD bank account (Chase) and a BTC exchange (Kraken),
**I want to** the pipeline to handle all three accounts with their respective currencies and CSV formats,
**so that** my consolidated journal shows all assets in all currencies, convertible to a single reporting currency.

**Acceptance criteria:**

- Each account has its own CSV column mapping and base currency.
- The journal contains postings in EUR, USD, and BTC.
- `hledger bal -X EUR` converts all holdings to EUR using exchange rates.

______________________________________________________________________

### US-X.4 — Unique transaction hashes prevent duplicates

**As a** user who might accidentally import the same CSV twice,
**I want to** every transaction to have a unique SHA256 hash based on its content,
**so that** the pipeline detects and rejects duplicate imports.

**Acceptance criteria:**

- Each `Transaction` has a `get_hash()` method producing a deterministic hash.
- Importing the same CSV twice does not create duplicate journal entries.
- Duplicate detection works across both CSV transactions and receipt-linked transactions.

______________________________________________________________________

### US-X.5 — GIF demos are auto-generated from integration tests

**As a** contributor who wants the story demos to always reflect the actual tool behaviour,
**I want to** the demo of a story to be a recording of the real program driven by a script, with the tests asserting on that same run,
**so that** the documentation never goes stale or shows fake/simulated output.

**Acceptance criteria:**

- A recorded story has one manifest under `scenarios/` that declares its invented fixtures and scripted answers once; the test, the video and the text in the diagram are all derived from one real run of it.
- The recording runs the real program in a real terminal (not simulated terminal output): asciinema records it and agg renders it. Only input files are shown as typed text; program output never is.
- What the page highlights during the video follows markers the program itself emits, not guessed timings; a step the recording does not reach is shown as such.
- Always-on tests fail when a committed artefact (run record, diagram text, marker file, receipt image) no longer matches the run, so a code change that alters a demo is red until the demo is recorded again.
- Videos are build artefacts: they are not committed but published as release assets the site links to.
- The demos that predate this way of recording (configuration, matching, plots) are moved to it as well. *[NOT YET IMPLEMENTED]*

______________________________________________________________________

### US-X.6 — Enforce one receipt image per transaction

**As a** user who wants a clean 1:1 relationship between receipt photos and receipt labels,
**I want to** the system to enforce that each receipt label references the photos of exactly one receipt, and each image is used by at most one label,
**so that** there is no ambiguity about which photo belongs to which transaction.

**Acceptance criteria:**

- Each receipt label JSON references the photos of exactly one receipt: one `raw_img_filepath`, or the photos of one group (`raw_img_filepaths`).
- The system warns or errors if two receipt labels reference the same image file.
- If a user has multiple photos of the same receipt (e.g. front and back), they group them before labelling (US-2a.4), so that the receipt gets one label.
- When two photos of one receipt were labelled separately anyway, the pipeline books the payments of that receipt once (the first label) and prints a warning that names both photos.
- For the edge case where a single purchase produces two card swipes (see US-3.12 WONTFIX), the user duplicates the photo and creates two separate receipt labels.

______________________________________________________________________

### US-X.7 — One-command setup on Windows

**As a** user on a managed Windows laptop, without admin rights, conda or git,
**I want to** set up the receipt-labelling TUI with one command,
**so that** I can label receipts on that laptop too.

**Acceptance criteria:**

- `py setup_windows`, run from a normal Command Prompt or PowerShell, needs only a 64-bit Python 3.10 or newer with tkinter.
- It downloads the sibling repositories as zip archives and installs them into a private environment under `%LOCALAPPDATA%\hledger-labeller`; when the laptop blocks the Python of that environment, it falls back to `pip install --user`.
- Before installing, it checks for the Microsoft C++ build tools and says where to get them.
- Afterwards `label_receipts.cmd config.yaml` in that folder starts the labelling.
- The labelling starts without AI suggestions (`--skip-ai`) unless the setup was run with `--with-ai`; `--ref` installs another branch than `main`.

______________________________________________________________________
