# Handover — demo videos in sync with one real run

Context for a fresh chat picking up this work. Date: 2026-10-28.
Branch: `visualisation-fix` in **hledger-preprocessor** and in
**tui-image-labeller** (both local, not pushed, not merged).

## Update 2026-11-29 — stories, diagram, routes and recordings of the November features

Working tree only (branch `story-animations`, nothing committed or pushed).

- **Stories**: 101 (was 67) in `user_stories/dag/userstory_dag_data.yaml`;
  `user_stories/userstories.md` is generated from it again. New sections:
  Private AI, Tags and Traceability, Backup and Restore.
- **Diagram**: 27 layers (was 16): events and projects, rules screen,
  categorisation rules, rule check, receipts answered before, private AI,
  tagged purchases, encrypted backup, backup repository, restored books,
  photos found again.
- **Terminal sessions** (`scenarios/sessions/`, see `scenarios/README.md`):
  real recordings of the rules screen, the pipeline, the tag backlog, backup
  and restore, training + AI-filled labelling, tag and skip while labelling.
  New: `scenarios/harness/session.py`, `gifs/automation/session_driver.py`,
  `gifs/scripts/record_session.sh`, `test/scenarios/test_sessions.py`.
- **Routes**: `user_stories/dag/user_flows.yaml` + `flows.py`: six routes on
  the landing page, one page each.
- **Fixtures**: bank rows of every scenario are positive amounts with `debit`
  now (the old `-42.17,debit` was booked as income by the real pipeline) and
  the opening journal uses the account the import uses; all six labelling
  goldens and videos were regenerated with the current labeller.
- **To publish**: the new videos are local (gitignored); upload them with
  `gifs/scripts/publish_media.sh` and push/merge so the deploy job runs.

## TL;DR

The per-story audit (`../claude_mds/visualisation_audit_2026-10-28.md`) found
that the demo videos, their highlight timing, the DAG node text and the tests
had drifted apart: stale or broken recordings, heuristic marker sidecars,
drivers that stalled on hard-coded screen text, TUI input bugs (dropped spaces,
un-replaceable defaults, silently skipped exchange rate), hand-made receipt
images, and a site generator that invented timestamps and fell back to the
wrong video. This branch makes every one of those a *derived* artefact of a
single real run per scenario and adds guards that fail when they drift.

```
scenarios/<id>.yaml ── fixtures + semantic answers + expectations + DAG bindings + recording plan
        │
        ├─ harness/materialize.py   real finance root (+ receipt image rendered from the manifest)
        ├─ receipt_editor.py        drives the REAL TUI; answers whatever question the TUI focuses
        ├─ scenarios/_runs/<slug>.run.json   golden: facts + label + fingerprint
        ├─ derive_dag.py            → user_stories/dag/userstory_dag_derived.yaml
        └─ gifs/scripts/record_scenario.sh   asciinema → agg → markers.py sidecar (focus markers,
                                              run fingerprint) → typed input segments → stitched video
```

## What changed (both repos)

**tui-image-labeller**

- Every question has a stable `question_id` (date, is_withdrawal, category,
  withdrawal_source, …, shop_name, …, subtotal, total_tax, done; `_2` suffix
  for the second account block).
- `TUI_LABELLER_FOCUS_MARKERS=1` makes the app write an invisible OSC string
  `ESC ] 9999 ; hp-focus=<question_id> BEL` after each redraw whose focused
  question changed. agg swallows it; the cast keeps it.
- Input fixes the recordings exposed: shop name/city/country accept spaces;
  a prefilled default (exchange rate `1`) is replaced by the first keystroke,
  also after a questionnaire rebuild; finishing a receipt with an unanswered
  required question is refused with a visible error instead of silently
  skipping the question; log path is portable (`TUI_LABELLER_LOG`).

**hledger-preprocessor**

- `scenarios/harness/answers.py`: `{question_id: Answer}` derived from the
  manifest (option indices computed from the config, currency enum order).
- `gifs/automation/receipt_editor.py`: marker-driven driver (no pattern waits,
  no fixed sleeps); fallback sequential filler only for an uninstrumented TUI.
- `gifs/automation/markers.py`: the one cast→sidecar converter; agg's exact
  time rule; asserts GIF length; writes `source: focus` and `run_fingerprint`.
- `gifs/automation/typed_segments.py` + `stitch_full_path.py`: typed *input*
  segments from the materialised files, stitched per `recording.stitch`.
- `gifs/automation/receipt_renderer.py`: receipt PNG + boxes (by question id)
  from the manifest; the TUI labels that same image.
- `gifs/automation/gif_to_mp4.py`: constant-frame-rate MP4s verified to be
  as long as their GIF (the old VFR conversion lost the 3 s closing hold when
  stitched, shifting every later marker); used by `common.sh` and
  `typed_segments.py`.
- Portable staleness traces: `gifs/.coveragerc` names packages instead of one
  machine's paths and `extract_coverage.py` derives the repo root from its
  location (both silently produced empty `_coverage.json` elsewhere).
- `gifs/scripts/record_scenario.sh` (+ six one-line `generate.sh` wrappers),
  `gifs/scripts/ensure_tools.sh`, `gifs/scripts/publish_media.sh`.
- `user_stories/dag/generate_site.py`: no synthetic timestamps, no section
  fallback video, honest "No demo recorded" placeholder, unmarked nodes shown
  as such; `userstory_dag_data.yaml` demo paths list only shown nodes.
- Guards: `test/scenarios/test_media_sync.py` (sidecar fingerprint == golden,
  every demo-path node has a marker, every focused field has a receipt box),
  `test_dag_sync.py`, `test_receipt_assets.py`, `test_answers.py`,
  `test_materialize.py`; `test/gif/test_highlight_alignment.py` checks marker
  times against the cast.
- Docs: `scenarios/README.md`, `gifs/claude.md`.

## Daily loop

```bash
gifs/scripts/ensure_tools.sh            # once per machine
scenarios/regenerate.sh [US-2b.3]       # real run → golden + DAG overlay
gifs/scripts/record_scenario.sh US-2b.3 # video + sidecars for that story
./build_userstories.sh --serve          # site
pytest test/scenarios -q                # guards
```

Commit goldens, overlay, sidecars and receipt assets. Videos stay gitignored;
`gifs/scripts/publish_media.sh --dry-run` shows what the `site-media` release
would receive (needs `gh` auth; ask before uploading).

## Gotchas

- Recording fidelity: pexpect logs the child's output only when it reads it.
  The driver therefore pumps the pty during every pause
  (`TuiNavigator.pause`) and records only the child's output
  (`logfile_read`); `markers.py` checks `hp-drv` (driver types X) against
  `hp-focus` (TUI focuses X) and parses markers across cast event boundaries
  (the first focus marker is routinely split by the pty).

- `common.sh` resets `PROJECT_ROOT` when sourced; `record_scenario.sh`
  restores it. Any new script sourcing `common.sh` must do the same.

- Never record two scenarios in parallel (timing) and never commit while one
  runs (pre-commit stashes the tree). One recording ≈ 1.5–2 min.

- `pyproject.toml` `testpaths` excludes `test/gif`; put always-on guards in
  `test/scenarios`. Real-TUI tests are `slow` and skip without the recorder.

- pre-commit: run the fixers twice before committing, `SKIP=pylint` (pylint
  not installed), and the pygrep hook rejects comments starting with "type".

## Pending

- Real journal segments (run the pipeline on the recorded run instead of
  omitting the segment); matching demos (US-3.x) consuming the TUI labels.
- Upload the new videos with `publish_media.sh` and verify the live site.
- Optional: CI job that records under xvfb and uploads to the release.
