# Visualisation Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every demo video, receipt highlight and DAG node a verified function of one real scenario run, and make the recording pipeline reproducible on any machine.

**Architecture:** The TUI emits invisible focus markers into the recorded terminal stream; a manifest-driven driver answers whatever question has focus; one converter turns the cast into the marker sidecar; the renderer produces receipt image and boxes from the same manifest; strict sync tests tie goldens, sidecars, assets and DAG together.

**Tech Stack:** Python 3.12 (conda env `hledger_preprocessor`), urwid 4, pexpect, Pillow, asciinema 2.4 + agg (recording), ffmpeg, pytest.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-10-28-visualisation-sync-design.md`.
- Only typed *input* data (config, categories, CSV) may be PIL-rendered. No hand-written outputs.
- TUI changes live in `tui-image-labeller` branch `visualisation-fix`; each cross-repo change carries a one-line comment in both repos.
- Functions: `@typechecked`, keyword-only (`*,`) unless `self` first, return annotations (project convention).
- Focus marker format: `ESC ] 9999 ; hp-focus=<question_id> BEL`; driver fallback `hp-drv=<question_id>`.
- Field/box vocabulary = TUI question ids.
- No silent waits: every pexpect wait has a timeout ≤ 15 s and raises.

______________________________________________________________________

### Task 1 (tui-image-labeller): question ids and input types

**Files:** Modify `receipts/BaseQuestions.py`, `receipts/WithdrawalQuestions.py`, `receipts/AccountQuestions.py`, `receipts/OptionalQuestions.py`, `question_app/reconfiguration/reconfiguration.py` (re-added `amount`, `match_choice`), `input_validation/InputType.py`, `input_validation/InputValidationQuestion.py`. Test: `test/urwid/test_question_ids.py`.
**Produces:** ids `date, is_withdrawal, category, withdrawal_source, withdrawal_currency, withdrawal_amount, bank_account, currency, amount, change, add_another, atm_fee, bank_fee, exchange_rate, match_choice, address_selector, shop_name, shop_street, shop_house_nr, shop_zipcode, shop_city, shop_country, subtotal, total_tax, done`; `InputType.NAME`.

- [ ] Test: ids of `BaseQuestions().base_questions`, `AccountQuestions([...],set()).account_questions`, `WithdrawalQuestions(...)` and `OptionalQuestions([]).optional_questions + get_manual_address_questions()` equal the list above; `valid_char` accepts `"Koffie Leute"`, `"H&M"`, `"W1D 1BS"` for NAME / LETTERS_AND_NRS; rejects `"&"` for LETTERS.
- [ ] Implement; run `pytest test/urwid -q`; commit.

### Task 2 (tui-image-labeller): defaults replaced on first keystroke

**Files:** Modify `question_app/create_widgets.py`, `input_validation/InputValidationQuestion.py`. Test: `test/urwid/test_default_replace.py`.

- [ ] Test: widget with default `"1.0"`; keypress `"1" "." "1" "7" "5"` → `edit_text == "1.175"`; a widget whose user pressed `left` first keeps the default and inserts.
- [ ] Implement `_default_untouched` flag (cleared by any editing key or `set_answer`), cursor at end; commit.

### Task 3 (tui-image-labeller): terminator guard, safe answers, post-CLI focus

**Files:** Modify `QuestionnaireApp.py` (`_first_unanswered_required() -> Optional[int]`, `run_from_question(*, question_index)`), `question_app/get_answers.py`, `ask_urwid_receipt.py`. Test: `test/urwid/test_terminator_guard.py`.

- [ ] Test: app with required vertical choice unanswered + done widget answered → `_handle_input("terminator")` does not raise `ExitMainLoop`, focus moves to the vertical question, error panel mentions it; `get_answers` on an unanswered vertical raises `ValueError` mentioning the question (not `int()`).
- [ ] Implement; after the matching CLI resume use `run_from_question(question_index=first_unanswered or next)`; commit.

### Task 4 (tui-image-labeller): focus markers and portable log path

**Files:** Create `tuis/urwid/focus_markers.py` (`format_focus_marker(*, question_id) -> str`, `FOCUS_MARKER_ENV = "TUI_LABELLER_FOCUS_MARKERS"`), modify `QuestionnaireApp.py` (wrap `loop.draw_screen`; `_focused_question_id()`; `_emit_focus_marker_if_changed()`; log path fallback). Test: `test/urwid/test_focus_markers.py`.

- [ ] Test: with env set and `sys.stdout` patched, `_emit_focus_marker_if_changed()` writes `\x1b]9999;hp-focus=date\x07` once, then nothing until focus changes; without env nothing is written.
- [ ] Implement; `pytest test/urwid -q`; commit.

### Task 5 (preprocessor): portable tooling

**Files:** Create `gifs/scripts/ensure_tools.sh`, `gifs/assets/fonts/{DejaVuSansMono.ttf,DejaVuSansMono-Bold.ttf,LICENSE}`; modify `gifs/scripts/common.sh` (`check_python_stack`, `AGG_CMD`, optional gifsicle, `--idle-time-limit`, headless + focus-marker env in `record_demo`), `gifs/automation/display/status.py` (jq→python fallback), `gifs/automation/yaml_typing_gif.py` (font path), `pyproject.toml` (`demos` extra).

- [ ] Run `ensure_tools.sh`; verify `asciinema --version`, `agg --version`; render a hand-written cast containing an OSC 9999 event with agg and confirm it renders without visible artefacts.
- [ ] Commit.

### Task 6 (preprocessor): manifest schema, answers, facts, materialise

**Files:** Create `scenarios/harness/answers.py` (`Answer`, `to_answers(*, manifest, config_path) -> dict[str, Answer]`, `tui_account_options(*, config_dict) -> list[str]`); modify `scenarios/harness/resolve.py` (withdrawal/accounts into `ReceiptDemoValues`), `scenarios/harness/run_scenario.py` (`build_facts` for withdrawal/multi-account/returns, `fingerprint`), `scenarios/harness/materialize.py` (generic import structure from config, CSV date assertion, renderer seeding), `test/fixtures/config_templates/*.yaml` (`date_format: dmy`). Tests: `test/scenarios/test_answers.py`, `test/scenarios/test_materialize.py`.

- [ ] Tests: `to_answers` for a withdrawal manifest yields `withdrawal_source` index of `at:triodos:checking` in the sorted option list, `is_withdrawal == "y"`, `exchange_rate == "1.175"`; split manifest yields `bank_account_2`/`amount_2`; materialise raises when a CSV row date is outside the window and `expect_mismatch` is false.
- [ ] Implement; commit.

### Task 7 (preprocessor): manifests for US-2b.3, 2b.4, 2b.5, 2b.10 and `recording:` blocks

**Files:** Create `scenarios/us_2b_3.yaml`, `us_2b_4.yaml`, `us_2b_5.yaml`, `us_2b_10.yaml`; modify `us_2b_1.yaml`, `us_2b_2.yaml` (`recording:`, `expect.shop_name: "Koffie Leute"`), `test/scenarios/test_scenarios.py` (`_label_field` keys).

- [ ] Commit (goldens regenerated in Task 9).

### Task 8 (preprocessor): marker-driven driver

**Files:** Modify `gifs/automation/receipt_editor.py` (`MarkerDrivenFiller`, legacy fallback with `hp-drv` markers, `run_label_receipt_demo(*, config_path, answers, demo_values, recording, keep_image)`, non-zero exit when no label, `after_state_field`); modify `gifs/automation/tui_navigator.py` (`expect_focus(*, timeout) -> str`); delete `real_label_*_demo.py`, `real_label_*_tui_demo.py`, `real_label_receipt_mismatch_demo.py`; update `setup_test_environment.py`. Test: `test/gif/test_receipt_editor_answers.py` (keys sent per `Answer` kind, pure functions).

- [ ] Commit.

### Task 9 (preprocessor): regenerate goldens with the real TUI

- [ ] `scenarios/regenerate.sh` for all six manifests (headless, ~80 s each); confirm `exchange_rate 1.175`, two transactions for 2b.4, returned 25 for 2b.5, shop names with spaces; `pytest test/scenarios -q`; commit goldens + overlay.

### Task 10 (preprocessor): receipt renderer and generated assets

**Files:** Create `gifs/automation/receipt_renderer.py` (`ReceiptView`, `view_from_manifest`, `view_from_label`, `render(*, view) -> tuple[Image, dict]`, `write_assets(*, manifest, out_dir)`, CLI `--all`); modify `test/helpers/seeders.py` (delegate), `materialize.py` (seed from view). Test: `test/gif/test_receipt_renderer.py` (boxes present for every field in the view; committed assets equal fresh render).

- [ ] Generate `gifs/assets/receipts/*.png|*_boxes.json`, delete hand-made ones; commit.

### Task 11 (preprocessor): markers module, record script, stitch check

**Files:** Create `gifs/automation/markers.py` (`parse_cast`, `rendered_times(*, events, idle_limit)`, `gif_total_duration`, `build_sidecar(*, cast, gif, tui_node, node_prefixes, fingerprint)`, CLI), `gifs/scripts/record_scenario.sh`; replace bodies of `gifs/{2b_label_receipt,2b_label_cash_receipt,2b_label_foreign_currency,2b_label_split_payment,2b_label_returned_items,2b_label_receipt_mismatch}/generate.sh` with wrappers; modify `stitch_full_path.py` (duration check, `run_fingerprint` passthrough), `generate_site.py` (import `rendered_times`). Test: `test/gif/test_markers.py`.

- [ ] Commit.

### Task 12 (preprocessor): site guards and DAG data

**Files:** Modify `user_stories/dag/generate_site.py` (no synthetic timestamps, no section fallback, honest "no demo" state), `user_stories/dag/userstory_dag_data.yaml` (`gif_video` for US-3.1/3.2/3.3/3.6/4.1/5.1/5.2, components = question ids, US-2b.3 narrative), `test/gif/test_highlight_alignment.py` (field names). Create `test/scenarios/test_media_sync.py`.

- [ ] Commit.

### Task 13 (preprocessor): record, verify, document

- [ ] `record_scenario.sh` for all six; frame-extract at marker times and inspect; `build_userstories.sh --site`; full `pytest`; update `scenarios/README.md`, `HANDOVER.md`, `gifs/scripts/publish_media.sh`; commit.
