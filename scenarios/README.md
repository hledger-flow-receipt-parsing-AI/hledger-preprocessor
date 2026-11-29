# Scenarios — one real run is the single source of truth

Each user-story demo used to be several separately authored things that drifted
apart: DAG node text in `userstory_dag_data.yaml`, demo answers in
`gifs/automation/*_demo.py`, fixtures in tests, hand-made receipt images, and
recordings whose highlight timing was reconstructed by per-demo heuristics.

Now **one manifest per scenario** (`scenarios/<id>.yaml`) declares the inputs
and the scripted answers once, and **one real run** of the actual
`hledger_preprocessor --tui-label-receipts` TUI produces everything else:

```
scenarios/<id>.yaml ─── manifest: fixtures, semantic answers, expectations,
        │                DAG bindings, recording (segments to stitch)
        ▼
harness/materialize.py ── real finance root: config, categories, CSV, opening
        │                  journal, hledger-flow import dirs, the receipt image
        │                  rendered from the manifest (receipt_renderer.py)
        ▼
gifs/automation/receipt_editor.py ── drives the REAL TUI (pexpect, headless).
        │   The TUI announces the focused question (focus markers); the driver
        │   answers it from {question_id: Answer} (harness/answers.py)
        ▼
scenarios/_runs/<slug>.run.json ── golden run record: facts + label +
        │                           fingerprint
   ┌────┴──────────────┬────────────────────────┬────────────────────────────┐
   ▼                   ▼                        ▼                            ▼
pytest             derive_dag.py            record_scenario.sh            receipt_renderer.py
test_scenarios     → userstory_dag_         records the SAME run under    → gifs/assets/receipts/
(real run ==       derived.yaml (overlay    asciinema → agg → MP4;        <stem>.png + _boxes.json
expect + golden)   over the base YAML)      markers.py turns the cast     (boxes keyed by question id)
                                            into the sidecar; typed input
                                            segments + stitch per manifest
```

Always-on guards (`test/scenarios/test_dag_sync.py`, `test_media_sync.py`,
`test/scenarios/test_receipt_assets.py`) fail the build when any derived artefact
no longer matches the golden run: a code change that alters the run is red
until `scenarios/regenerate.sh` and `gifs/scripts/record_scenario.sh` are
re-run and their outputs committed.

## The manifest

```yaml
id: US-2b.3
title: ...
section: "Step 2b: Receipt Labelling"
gif_video: 2b3_full_path                 # stem of the stitched video

fixtures:
  config_template: 1_bank_5_assets.yaml  # test/fixtures/config_templates/
  categories: {...}                      # categories.yaml content
  starting_journal: |                    # opening balances
  bank_csv: {filename, header, rows, expect_mismatch}
  receipt_image_stem: atm_london         # the image the TUI labels = the page's image

script:                                  # semantic answers, ONE place
  date: "2025-03-20"
  time: "14:00"
  withdrawal: {source_account, source_currency, amount_debited, atm_fee,
               bank_fee, exchange_rate}  # ATM withdrawal flow
  accounts: [{account, currency, amount, change}, ...]   # split payments;
                                         # a block with change > amount is a RETURN
  mismatch: {choice, cli: [{expect, send}], resume_expect}  # inline matching CLI
  account / currency / amount / change   # legacy single block
  shop: {name, street, house_nr, zipcode, city, country}
  subtotal: "" ; total_tax: "7.35"

expect:                                  # asserted against the REAL label JSON
  the_date, receipt_category, shop_name, shop_zipcode, ..., account, currency,
  tendered_amount_out, change_returned, total_tax, n_account_transactions,
  account_2, amount_2, returned_amount, source_account, debited_amount,
  debited_currency, withdrawn_amount, exchange_rate, atm_fee, bank_fee

dag:
  segment_nodes: [...]
  node_bindings: {node_id: {label, desc}} # templates filled from run facts
                                         # + plain values (harness/display.py)

recording:
  demo_dir: 2b_label_foreign_currency    # gifs/<demo_dir>/{recordings,output}
  title: "..."
  tui_node: tui_atm_100gbp
  node_markers: {img, nolbl, lbl, match_cli}
  after_state_field: ".withdrawal_metadata.exchange_rate"
  segment_markers: {config: {accounts: [...], dir_paths, file_names,
                    categorisation, matching_algo}, categories, starting_journal,
                    bank_csv}             # DAG ids for the typed input segments
  stitch: [config, categories, starting_journal, bank_csv, tui]
```

Templates may use the raw facts (`{amount}`, `{change}`, `{account_bank}`)
and the plain values `harness/display.py` derives from them: `{paid}` (handed
over minus change, "€5"), `{handed_over}`, `{change_back}`, `{pay_method}`
("by card"/"with cash"), `{account_words}` ("your wallet"), `{date_words}`,
`{category_leaf}`, `{withdrawn_money}`, `{debited_money}`, `{rate_words}`,
`{spent}`, `{paid_total}`. They are computed when the overlay is built, not
stored in the run record, so rewording never changes a fingerprint.
`test/scenarios/test_display.py` keeps the overlay current and rejects
doubled words ("wallet wallet").

The same values fill `user_stories/dag/question_captions.yaml`: one plain
caption per TUI question id, shown beside the highlighted receipt line while
the video is on that question. `test/scenarios/test_captions.py` fails when a
recorded question has no caption, and when a typed exchange rate does not
follow the TUI's "1 source = X destination" convention.

`harness/answers.py` resolves the semantic answers to TUI inputs keyed by the
TUI's `question_id`s (tui-image-labeller): vertical choices against the exact
option list the TUI shows (sorted unique `holder:bank:type`; `Currency` enum
order), `y`/`n` toggles by their letter shortcut. The question ORDER is owned
by the TUI: the driver answers whatever is focused, so withdrawal, split,
return and inline-CLI flows need no per-demo code.

## Commands

```bash
# prerequisites once per machine (asciinema, agg, ffmpeg, python stack, hledger)
gifs/scripts/ensure_tools.sh

# real run + golden + DAG overlay (all manifests, or the ones named)
scenarios/regenerate.sh [US-2b.3 ...]

# record the demo video of one scenario (materialise -> asciinema -> agg ->
# sidecar -> typed input segments -> stitched full-path video)
gifs/scripts/record_scenario.sh US-2b.3
./build_userstories.sh --gif 2b_label_foreign_currency      # same, via the wrapper

# receipt images + boxes for every manifest
python -m gifs.automation.receipt_renderer --all

# site
./build_userstories.sh --site --serve

# publish the referenced videos to the `site-media` release (needs gh)
gifs/scripts/publish_media.sh --dry-run
```

Runs are headless (`MPLBACKEND=Agg`, `HLEDGER_PREPROCESSOR_HEADLESS=1`) and
record with `TUI_LABELLER_FOCUS_MARKERS=1`; `record_scenario.sh` sets all of
them. `run_scenario.py ... --check` diffs a fresh run against the golden.

## What is real, what is typed

- The TUI segment is always the real program driven by the scripted answers.
- The config, categories, opening-journal and bank-CSV segments are *typed
  renderings of the input files the run actually used* (read back from the
  materialised root). Showing inputs this way is allowed; outputs (labels,
  journals) are never rendered by hand — a journal segment appears only when
  it is produced by the real pipeline.
- The receipt image is rendered from the manifest; the TUI labels that same
  image, and the site highlights its boxes by question id.

## Timing

The recording is only as honest as the relay: the driver records just the
TUI's output (`logfile_read`) and pumps the pty during every pause so each
redraw is in the cast at the moment it happened; it also stamps
`hp-drv=<question_id>` before typing, which `markers.py` checks against the
TUI's focus markers.

`gifs/automation/markers.py` is the only cast → sidecar converter. Rendered
time follows agg's rule exactly (every inter-event gap capped at
`--idle-time-limit`, plus the last-frame hold) and the builder FAILS when the
GIF length contradicts the computed timeline instead of stretching it. Field
timing comes from the TUI's focus markers (`ESC ] 9999 ; hp-focus=<id> BEL`),
so a field lights up on the receipt exactly when the TUI focuses it. Nodes the
recording never reaches get no timestamp (the page marks them "not shown"); no
synthetic timestamps are generated.

## Terminal sessions: everything that is not one receipt

A labelling scenario covers one receipt in the labelling TUI. The rules
screen, the tag backlog, a backup and its restore, the pipeline and the
training of the local AI are **terminal sessions**: one real run of the real
program in a real shell, on invented books.

```
scenarios/sessions/<slug>.yaml ── root (which invented books), steps (the
        │   commands typed at the prompt, what is waited for on the screen,
        │   the keys pressed), captions, expect, DAG bindings
        │   (+ <slug>.py: setup(ctx) for extra folders, collect(ctx) -> facts)
        ▼
harness/session.py ── builds <tmp>/hp_session_<slug>/{finance,home,stubs}
        │   (a fresh home folder: nothing of the real one is read or written)
        ▼
gifs/automation/session_driver.py ── a real bash in a pty; types each
        │   command, waits for the real screen (pyte), presses the keys,
        │   checks every exit status; emits only invisible markers
        ▼
scenarios/_runs/session_<slug>.run.json ── golden: facts + step results +
        │                                   fingerprint
   ┌────┴───────────────┬─────────────────────────┬──────────────────────┐
   ▼                    ▼                         ▼                      ▼
pytest               derive_dag.py             record_session.sh       story pages
test_sessions.py     node label/desc from      the SAME run under      captions per
(always-on guards    the run's facts           asciinema -> agg ->     step, video
 + slow real run)    (dag.node_bindings)       MP4 + sidecar markers   starts at a step
```

```yaml
id: tag_backlog
title: "Say what purchases were for"
stories: [US-T.2, US-T.3, US-T.4, US-T.5]   # the stories this video shows
gif_video: t2_tag_backlog                   # stem of video and sidecar
demo_dir: t_tag_backlog                     # gifs/<demo_dir>/{recordings,output}
terminal: {rows: 30, cols: 132}
hooks: scenarios.sessions.tag_backlog       # optional setup(ctx) / collect(ctx)
tui_node: tui_x                             # when the session labels a receipt

root:
  scenario: US-2b.1        # config, categories, bank CSV, receipt photo of it
  label_from_run: true     # ... with the label its real labeller run wrote
  bank_rows: [...]         # more bank rows (money out = positive, "debit")
  replace_bank_rows: true  # ... instead of the scenario's own rows
  rules: [...]             # more rules for categorisation_rules.yaml
  demo_rules: false        # ... and none of the scenario's demo rules
  files: {tags.yaml: "..."}

steps:
  - id: backlog            # also the caption id: marker step__backlog
    node: [tag_events_file]              # DAG nodes on screen from here
    caption: "plain words, shown under the video on the story page"
    run: "hledger_preprocessor --config config.yaml --tag-backlog"
    tui: top               # show pressed keys (top right; true = bottom right)
    screen:                # while the command runs
      - {see: "q quit"}                  # wait for text on the real screen
      - {key: e, node: tag_event_x}      # a key; a node appears now
      - {type: "commute"}                # typed key by key
      - {secret: "passphrase"}           # sent at once (getpass prompts)
      - {stream: "Pushed."}              # wait for text in the output
      - {focus: date}                    # wait for a labeller question
      - {answers: US-2b.1, first: date}  # answer the labeller as that
                                         # scenario scripts it
      - {pause: 1.5}
    expect: ["change(s) this run"]       # must be in the step's output
    exit: 0                              # or: nonzero

expect: {receipt_tags: ["winter-market"]}   # asserted on the run's facts
dag:
  node_bindings:
    tag_event_x: {layer: tags, label: "In {event_name}", desc: "..."}
```

Commands:

```bash
python -m scenarios.harness.session tag_backlog            # real run, facts
SESSION_DEBUG_SCREENS=/tmp/screens python -m scenarios.harness.session tag_backlog
                                    # ... and the screen as text after every action
python -m scenarios.harness.session tag_backlog --check    # fresh run == golden
UPDATE_GOLDEN=1 gifs/scripts/record_session.sh tag_backlog # record; the recorded
                                    # run becomes the golden (video = tests = DAG)
python -m scenarios.harness.derive_dag                     # overlay from goldens
```

Rules that keep it honest:

- Facts are read from what the run left on disk (or from the numbers the
  program printed) and must not depend on the time or the folder.
- A node a session shows must exist in `userstory_dag_data.yaml` in the layer
  its binding names; a story of a session lists in `demo_paths` only nodes
  the recording marks (`test/scenarios/test_sessions.py`).
- Bank rows follow the program's convention: money out is a positive amount
  with `debit`, money in a positive amount with `credit`. A negative amount
  with `debit` is booked as income.
- The cast of a session is kept as recorded (`SKIP_CAST_POSTPROCESS=1`): the
  legacy clean-up deletes lone spaces, which are the spaces of typed commands.

## Adding a scenario

1. Copy a manifest, set `id`, `title`, `gif_video`, fixtures, `script`,
   `expect`, `dag.node_bindings`, `recording`.
1. `scenarios/regenerate.sh <id>` — confirm the printed facts.
1. `python -m gifs.automation.receipt_renderer --scenario <id>`.
1. Add the story's `gif_video`/`receipt_image`/`demo_paths` in
   `user_stories/dag/userstory_dag_data.yaml`; `demo_paths` lists only nodes the
   recording shows.
1. Create `gifs/<demo_dir>/generate.sh` as a one-line wrapper around
   `record_scenario.sh <id>`, record, commit goldens + overlay + sidecars +
   receipt assets (videos are release-hosted, never committed).
