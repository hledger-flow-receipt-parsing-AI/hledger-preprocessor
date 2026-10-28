# Design: demo videos, receipt highlights and DAG derived from one real run

Date: 2026-10-28. Branch: `visualisation-fix` (hledger-preprocessor + tui-image-labeller).
Problem statement and evidence: `../../../../claude_mds/visualisation_audit_2026-10-28.md`
(repo-external knowledge base) — stale/garbage recordings, heuristic marker timing, driver
stalls, fake outputs, hand-made receipt images, unenforced driver↔TUI contract.

## Principle

One real scripted run per scenario is the only source. Every artefact — golden run record, DAG
overlay, receipt image + boxes, cast, marker sidecar, video, journal text — is a pure function of
that run, and the build fails when any of them drifts. Timing is **observed** (emitted by the TUI
into the recorded terminal stream), never inferred. Only typed *input* data (config, categories,
CSV) may be PIL-rendered; outputs must come from the real pipeline or be omitted.

## Components

### 1. tui-image-labeller (small, additive)

- Every question gets an explicit `question_id` (`date`, `is_withdrawal`, `category`,
  `withdrawal_source`, `withdrawal_currency`, `withdrawal_amount`, `bank_account`, `currency`,
  `amount`, `change`, `add_another`, `atm_fee`, `bank_fee`, `exchange_rate`, `match_choice`,
  `address_selector`, `shop_*`, `subtotal`, `total_tax`, `done`). The existing duplicate counter
  yields `bank_account_2` … for the second account block.
- **Focus markers**: when `TUI_LABELLER_FOCUS_MARKERS=1`, `QuestionnaireApp` wraps
  `loop.draw_screen` and, after every redraw whose focused question differs from the previous
  one, writes `ESC ] 9999 ; hp-focus=<question_id> BEL` to stdout and flushes. Terminals and agg
  swallow unknown OSC strings; asciinema records them with the exact timestamp.
- Prefilled defaults: cursor starts at the end and the first typed character replaces the
  untouched default (`InputValidationQuestion._default_untouched`).
- Input types: `InputType.NAME` (letters, digits, space, `&'-./`) for shop name; city/country →
  `LETTERS_AND_SPACE`; `LETTERS_AND_NRS` also accepts space (zipcode, house nr).
- Terminator guard: `_handle_input("terminator")` refuses to exit while a required question is
  unanswered: focuses the first unanswered one, paints it red, writes the error panel.
  `get_answers` raises a clear error instead of `int('')`.
- After the inline matching CLI returns, focus goes to the first unanswered question, not to
  "position + 1" (which skipped the address selector and caused the US-2b.10 crash).
- Log file: legacy `<repo>/../log.txt` if writable, else `$TUI_LABELLER_LOG` or
  `<tmpdir>/tui_labeller.log`.

### 2. Scenario manifests (`scenarios/*.yaml`) — one per demo story

Existing keys plus:

```yaml
script:
  withdrawal: {source_account: {bank, account_type}, source_currency, amount_debited,
               atm_fee, bank_fee, exchange_rate}        # US-2b.3
  accounts: [{account, currency, amount, change}, …]    # US-2b.4 (split), US-2b.5 (return =
                                                        #   second block with change > amount)
  mismatch: {choice: "Enter matching CLI",
             cli: [{expect: "Widen the amount margin", send: "4"},
                   {expect: "widen the date range", send: "3"}],
             resume_expect: "Found unique match"}       # US-2b.10
fixtures:
  bank_csv: {…, expect_mismatch: false}   # materialise asserts the row date is within the
                                          # matching window of script.date unless true
recording:
  demo_dir: 2b_label_foreign_currency
  title: "Step 2b: Label Foreign-Currency Receipt (GBP)"
  tui_node: tui_atm_100gbp
  node_markers: {img: img_atm_gbp, nolbl: nolbl_atm_100gbp, lbl: lbl_atm_100gbp}
  after_state_field: ".withdrawal_metadata.exchange_rate"
  stitch: [1a_setup_config/cfg_1b5a, 1b_add_category/cat_basic, 2b_data_files/starting_journal,
           2b_data_files/bank_csv_atm_gbp, SELF, 3b_foreign_currency_match/3b_foreign_currency_match]
receipt:                                   # drives the renderer (section 4)
  lines: […]                               # optional overrides; default layout from script
```

All config templates declare `date_format: dmy`. `resolve.to_answers()` maps the script to
`{question_id: Answer}` (vertical indices against the TUI's real sorted option list, currency
indices against the `Currency` enum). `run_scenario.build_facts()` covers withdrawal and
multi-account labels (`net_bought_items` may be null for withdrawals). `expect:` keys gain
`exchange_rate`, `withdrawn_amount`, `debited_amount`, `n_account_transactions`, `account_2`,
`amount_2`, `returned_amount`, `shop_*`. The run record gets `fingerprint` = sha256 of the
canonical facts+label JSON.

### 3. Driver (`gifs/automation/receipt_editor.py`)

Marker-driven loop: wait for `hp-focus=<id>`, look up the answer for `<id>`, send it, repeat
until `done`; horizontal choices are answered by their letter shortcut (`y`/`n`) or by
Right×index + Enter; the inline CLI is driven by `script.mismatch.cli`. No pattern waits that
can expire silently: every wait has a short timeout and fails loudly. If the TUI emits no markers
(uninstrumented TUI) the legacy sequential filler runs and the driver emits `hp-drv=<id>`
markers itself. `run_label_receipt_demo` exits non-zero when no label was produced and shows the
manifest's `after_state_field`. The four per-story driver modules with inline configs are
deleted; every demo is `SCENARIO_ID=<id> python -m gifs.automation.receipt_editor`.

### 4. Receipt renderer (`gifs/automation/receipt_renderer.py`)

Single PIL renderer (moved out of `test/helpers/seeders.py`, vendored DejaVu fonts under
`gifs/assets/fonts/`) that takes a view-model built from the manifest (or from a label JSON for
the test seeder) and emits `<stem>.png` + `<stem>_boxes.json` whose field keys are question ids.
`materialize()` seeds the same rendering as `<stem>.jpg`; `build_userstories.sh --site` and a
sync test keep `gifs/assets/receipts/` equal to a fresh render. Withdrawal slips show withdrawn
amount, debited amount, rate, fees, source card and destination wallet.

### 5. Markers module (`gifs/automation/markers.py`) and recording script

`markers.py` is the only cast→sidecar converter: parses `@@NODE:` and `hp-focus=`/`hp-drv=`
events, computes rendered time with one compression model shared with `generate_site.py`,
asserts the GIF's summed frame durations match that timeline within 0.1 s, maps ids to
`<tui_node>__<id>` keys, writes `<demo>_markers.json` with `run_fingerprint`.
`gifs/scripts/record_scenario.sh <ID>` replaces the five copy-pasted generate.sh bodies (each
becomes a one-line wrapper): record under asciinema with `HLEDGER_PREPROCESSOR_HEADLESS=1 MPLBACKEND=Agg TUI_LABELLER_FOCUS_MARKERS=1`, render with agg `--idle-time-limit` passed
explicitly, convert, build the sidecar, stitch per `recording.stitch`, verify durations.
`stitch_full_path.py` fails when the output duration differs from the sidecar sum by > 0.25 s.

### 6. Site generator guards

No synthetic timestamps: nodes without a marker are simply not in `TIMESTAMPS`. No
section-level video fallback: stories without `gif_video` render "No demo recorded yet" in both
local and release mode; stories with a dedicated recording (US-3.1/3.2/3.3/3.6, 4.1, 5.1, 5.2)
declare it. `components` of TUI nodes use question ids. `test/scenarios/test_media_sync.py`
asserts for every manifest: a sidecar exists, its `run_fingerprint` equals the golden's, every
`demo_paths` node of the story has a marker, and every field marker has a box (or is listed in
`receipt.no_box`).

### 7. Tooling (`gifs/scripts/ensure_tools.sh`)

Installs/validates: asciinema (pip), agg (release binary, accepted as `agg` or `asciinema-agg`),
ffmpeg, optional gifsicle, jq-or-python fallback; preflight checks import `hledger_preprocessor`,
`tui_labeller`, `pexpect` instead of checking a conda env name; no `/tmp` or font paths
hardcoded; demo deps declared in `pyproject.toml` `[project.optional-dependencies] demos`.

## Out of scope

Matching-step demos consuming the TUI label (US-3.x) and journal segments produced by the real
pipeline are prepared for (stitch lists are data, fake journal segments are removed) but the
pipeline run inside the harness is a follow-up unless time permits.

## Testing

- tui-image-labeller: unit tests for ids, default replacement, input types, terminator guard,
  focus-marker emission (fake stdout).
- hledger-preprocessor: fast tests (`test_dag_sync`, `test_media_sync`, renderer sync, resolve),
  slow real-run tests per manifest (local), frame-extraction spot check of recorded videos at
  marker times (manual, documented in the audit).
