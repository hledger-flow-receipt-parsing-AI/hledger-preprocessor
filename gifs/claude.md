# GIF / demo-video generation — rules and workflow

Read this before touching anything under `gifs/`, `scenarios/` or
`user_stories/dag/`.

## Non-negotiable rules

1. **Never fake program output.** The TUI/CLI segment of every demo is a real
   `hledger_preprocessor --tui-label-receipts` run recorded under asciinema.
   Do not edit `src/` to make a recording look nicer, do not hand-write label
   JSON, journals, marker timestamps or DAG node text.
1. **Typing *inputs* is the one allowed display technique.** The config,
   categories, opening journal and bank CSV segments are rendered by
   `gifs/automation/typed_segments.py` from the files the real run actually
   used (read back from the materialised finance root). Outputs (labels,
   journals, matches) are never rendered this way; a journal segment may only
   appear when the real pipeline produced it.
1. **One manifest per story** (`scenarios/<id>.yaml`) owns fixtures, scripted
   answers, expectations, DAG bindings and the recording plan. Nothing about a
   story is typed twice. `scenarios/README.md` documents the format.
1. **No heuristics for timing.** The TUI emits an invisible focus marker
   (`ESC ] 9999 ; hp-focus=<question_id> BEL`, enabled by
   `TUI_LABELLER_FOCUS_MARKERS=1`) every time the focused question changes;
   `gifs/automation/markers.py` turns the cast into the sidecar with agg's own
   time rule and fails when the GIF length disagrees. Nodes a recording does
   not reach get no timestamp — the site says so instead of guessing.

## Recording fidelity rules (learned the hard way)

- The driver records **only the child's output** (`logfile_read`). Logging
  sent keys paints phantom characters at the cursor until the TUI's next
  redraw (the historical "1.01.175" exchange-rate frames).
- pexpect reads the child's output only when asked. Every pause in the
  driver goes through `TuiNavigator.pause()`, which pumps the pty with a
  timeout-only `expect`, so each TUI redraw lands in the cast when it happens
  instead of at the next `expect`. Never `time.sleep` while the TUI is alive.
- Every GIF becomes an MP4 through `gifs/automation/gif_to_mp4.py`: constant
  frame rate with the GIF's frame delays applied while decoding, verified to
  be as long as the GIF. A plain `ffmpeg -i x.gif x.mp4` is variable frame
  rate and loses the 3 s closing hold when the stitch re-times it, so the
  stitched video came out seconds short and every later marker drifted.
- The driver emits `hp-drv=<question_id>` right before keying an answer in;
  `markers.py` refuses a recording where that marker is not inside the TUI's
  own `hp-focus=<question_id>` window, and the GIF-length check refuses a
  cast/GIF pair rendered with a different idle limit.

## How a story demo is produced

```
gifs/scripts/record_scenario.sh US-2b.3          # or: gifs/2b_label_foreign_currency/generate.sh
  1 materialise fixtures  -> $TMPDIR/hledger_scenario_us_2b_3   (harness/materialize.py)
  2 record the real TUI   -> gifs/<demo_dir>/recordings/<demo>.cast (receipt_editor.py drives it)
  3 agg + ffmpeg          -> output/<demo>.gif / .mp4
    markers.py            -> output/<demo>_markers.json  (source: focus, run_fingerprint)
  4 typed input segments  -> output/<slug>_{config,categories,starting_journal,bank_csv}.mp4 (+ sidecars)
  5 stitch per manifest   -> output/<gif_video>.mp4 + _markers.json
```

The driver answers *whatever question the TUI focuses* from
`scenarios/harness/answers.py` (`{question_id: Answer}`), so a new TUI question
order needs no per-demo code; a new question needs an `Answer` resolver and a
manifest field.

The golden run record (`scenarios/_runs/<slug>.run.json`) carries a
`fingerprint` of the run's facts; the recording's sidecar carries the
fingerprint of the run it recorded. `test/scenarios/test_media_sync.py` fails
when they differ, so: **code or manifest change → `scenarios/regenerate.sh` →
`gifs/scripts/record_scenario.sh <id>` → commit goldens, overlay, sidecars,
receipt assets.** Videos/GIFs/casts are gitignored and uploaded with
`gifs/scripts/publish_media.sh` (asks before touching the release).

## Staleness traces

Each recording also writes `output/<demo>_coverage.json`: the Python files
the demo executed (coverage auto-start via `gifs/.coveragerc`, packages named
by import name so it works on any checkout). The `check-gif-staleness`
pre-commit hook compares changed files against these traces and warns when a
demo needs re-recording. An empty `files_touched` means the trace is broken,
not that nothing ran.

## Receipt images

`gifs/automation/receipt_renderer.py` renders every manifest's receipt to
`gifs/assets/receipts/<stem>.png` + `<stem>_boxes.json` (boxes keyed by TUI
question id). The TUI labels that same image, and the site highlights the box
of the question the TUI has focused, with a plain caption beside it
(`user_stories/dag/question_captions.yaml`). `test/scenarios/test_receipt_assets.py`
keeps the committed assets equal to the renderer's output. A withdrawal slip
prints the rate as the TUI asks for it: `1 EUR = 0.8511 GBP`.

## Plain words on the site

The site is read by people who never kept accounts. `user_stories/dag/plain_words.py`
rewrites every displayed text (story YAML stays developer wording): no story
numbers, no TUI/CSV/DAG/layer, no keyboard-shortcut hints.
`test/site/test_plain_words.py` builds the site and fails on any of them.

## Tools and environment

`gifs/scripts/ensure_tools.sh` installs/checks asciinema 2.4.0, agg, ffmpeg,
gifsicle (optional), jq, hledger, hledger-flow; `--check` only reports.
`common.sh` exports `HLEDGER_PREPROCESSOR_HEADLESS=1 MPLBACKEND=Agg TUI_LABELLER_FOCUS_MARKERS=1` for every recording. Recordings are real-time
(70–120 s each); never run two in parallel and never commit while one runs
(pre-commit stashes the working tree).

## Legacy demos

`gifs/1a_*`, `1b_*`, `2a_*`, `3_*`, `4_*`, `5_*` predate the scenario harness.
They may be stitched into story videos only through a manifest's
`recording.stitch` entry (`<demo_dir>/<stem>`); do not extend them with new
fake content. Plotly demos still use synthetic data — do not build on them.

## Commands

```bash
# one story: re-record its video, rebuild the site, serve it (port 8059)
./build_userstories.sh --gif 2b_label_foreign_currency --serve
# every demo (config-dependent legacy demos need --config <path>)
./build_userstories.sh --gifs --serve
# site only: rebuild artifacts + site and serve, no recording
./build_userstories.sh --serve
# guards (run in CI too)
pytest test/scenarios test/site -q
```
