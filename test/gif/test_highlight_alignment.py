"""E2E test: verify receipt field highlighting aligns with video timestamps.

Two levels of verification:

1. **DOM consistency** (TestHighlightAlignment, TestHighlightTransitions):
   Uses Playwright to load the generated US-2b.1 HTML page, seek the video
   to each field's marker timestamp, and assert that exactly the correct SVG
   bounding-box rect has the CSS 'active' class.

2. **Cast ground truth** (TestCastGroundTruth):
   Re-derives every scenario's sidecar from its .cast with
   gifs/automation/markers.py and compares it with the committed sidecar,
   and checks that the driver typed each answer while the TUI reported that
   question focused (``hp-drv`` vs ``hp-focus`` markers).  No heuristics:
   both timelines are written by the programs themselves.

Run:
    source ~/miniconda3/etc/profile.d/conda.sh && conda activate hledger_preprocessor  # noqa: E501
    pytest test/gif/test_highlight_alignment.py -v
"""

import json
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SITE_DIR = PROJECT_ROOT / "user_stories" / "dag" / "site"
STORY_HTML = SITE_DIR / "stories" / "US-2b.1.html"
MARKERS_JSON = (
    PROJECT_ROOT
    / "gifs"
    / "2b_label_receipt"
    / "output"
    / "2b1_full_path_markers.json"
)
SEGMENT_MARKERS_JSON = (
    PROJECT_ROOT
    / "gifs"
    / "2b_label_receipt"
    / "output"
    / "2b_label_receipt_markers.json"
)
CAST_FILE = (
    PROJECT_ROOT
    / "gifs"
    / "2b_label_receipt"
    / "recordings"
    / "2b_label_receipt.cast"
)


def _parse_field_markers(markers: dict) -> list:
    """Extract TUI field-level markers sorted by timestamp.

    Only considers markers with parent prefix ``tui_`` (receipt TUI fields),
    not category markers like ``cat_basic__groceries``.

    Returns list of (field_name, timestamp, parent_node, full_key) tuples,
    sorted by timestamp ascending.
    """
    fields = []
    for key, ts in markers.items():
        if "__" in key:
            parent, field = key.split("__", 1)
            # Only TUI field markers drive receipt overlay highlighting
            if parent.startswith("tui_"):
                fields.append((field, ts, parent, key))
    fields.sort(key=lambda x: x[1])
    return fields


def _field_active_ranges(fields: list) -> list:
    """Compute the time range each field is active.

    Returns list of (field_name, start_time, end_time, parent_node) tuples.
    The end_time is the start of the next field (or start + 2s for the last).
    """
    ranges = []
    for i, (field, ts, parent, _key) in enumerate(fields):
        if i + 1 < len(fields):
            next_ts = fields[i + 1][1]
        else:
            next_ts = ts + 2.0
        ranges.append((field, ts, next_ts, parent))
    return ranges


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def browser_page():
    """Launch a headless Chromium browser and open the US-2b.1 story page."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright not installed")

    if not STORY_HTML.exists():
        pytest.skip(f"Generated site not found: {STORY_HTML}")

    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto(f"file://{STORY_HTML}")
    # Wait for the page JS to initialise
    page.wait_for_function("typeof TIMESTAMPS !== 'undefined'", timeout=5000)
    yield page
    browser.close()
    pw.stop()


@pytest.fixture(scope="module")
def field_ranges():
    """Load marker timestamps and compute per-field active ranges."""
    if not MARKERS_JSON.exists():
        pytest.skip(f"Markers JSON not found: {MARKERS_JSON}")

    data = json.loads(MARKERS_JSON.read_text())
    markers = data.get("markers", {})
    fields = _parse_field_markers(markers)
    if not fields:
        pytest.skip("No field-level markers found in markers JSON")
    return _field_active_ranges(fields)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _seek_and_check(page, seek_time: float) -> dict:
    """Seek video to *seek_time*, fire timeupdate, return highlight state.

    Returns dict with:
      - active_fields: list of data-field values with class 'active'
      - all_opacities: dict of {field_name: computed_opacity}
    """
    result = page.evaluate(
        """(seekTime) => {
        var v = document.querySelector('video');
        if (!v) return {error: 'no video element'};
        v.currentTime = seekTime;
        v.dispatchEvent(new Event('timeupdate'));

        var rects = document.querySelectorAll('.receipt-overlay rect[data-field]');  # noqa: E501
        var activeFields = [];
        var inactiveFields = [];
        rects.forEach(function(r) {
            var field = r.getAttribute('data-field');
            if (r.classList.contains('active')) {
                activeFields.push(field);
            } else {
                if (inactiveFields.indexOf(field) === -1) inactiveFields.push(field);  # noqa: E501
            }
        });
        return {active_fields: activeFields, inactive_fields: inactiveFields};
    }""",
        seek_time,
    )
    return result


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
# Fields that have both a marker timestamp AND a bounding-box rect in the
# SVG overlay.  Fields present in the markers JSON but absent from the
# boxes JSON (e.g. "change") have no visual rect and cannot be highlighted.
BOXES_JSON = (
    PROJECT_ROOT / "gifs" / "assets" / "receipts" / "ekoplaza_card_boxes.json"
)


def _get_highlightable_fields() -> list:
    """Return fields that exist in both the boxes JSON and the markers JSON."""
    if not BOXES_JSON.exists() or not MARKERS_JSON.exists():
        return []
    boxes_data = json.loads(BOXES_JSON.read_text())
    markers_data = json.loads(MARKERS_JSON.read_text())
    box_fields = set(boxes_data.get("fields", {}).keys())
    marker_fields = set()
    for key in markers_data.get("markers", {}):
        if "__" in key and key.split("__")[0].startswith("tui_"):
            marker_fields.add(key.split("__", 1)[1])
    return sorted(box_fields & marker_fields)


ALL_FIELDS = _get_highlightable_fields()


class TestHighlightAlignment:
    """Verify that receipt field highlighting matches video timestamps."""

    def test_page_has_timestamps(self, browser_page):
        """Sanity check: TIMESTAMPS JS object is present and non-empty."""
        count = browser_page.evaluate("Object.keys(TIMESTAMPS).length")
        assert count > 0, "TIMESTAMPS object is empty"

    def test_page_has_overlay_rects(self, browser_page):
        """Sanity check: SVG overlay rects exist for known fields."""
        rect_count = browser_page.evaluate(
            "document.querySelectorAll('.receipt-overlay"
            " rect[data-field]').length"
        )
        assert rect_count >= len(ALL_FIELDS) - 1, (
            f"Expected at least {len(ALL_FIELDS) - 1} overlay rects, got"
            f" {rect_count}"
        )

    @pytest.mark.parametrize(
        "field_name",
        ALL_FIELDS,
        ids=ALL_FIELDS,
    )
    def test_field_highlighted_at_correct_time(
        self, browser_page, field_ranges, field_name
    ):
        """At the midpoint of field F's active range, only F is highlighted."""
        # Find this field's range
        matching = [r for r in field_ranges if r[0] == field_name]
        if not matching:
            pytest.skip(f"No marker for field '{field_name}'")

        field, start, end, parent = matching[0]
        # Seek to 30% into the range (not midpoint — avoids edge near transitions)  # noqa: E501
        seek_time = start + (end - start) * 0.3

        result = _seek_and_check(browser_page, seek_time)

        if "error" in result:
            pytest.fail(f"Browser error: {result['error']}")

        active = result["active_fields"]

        # The target field MUST be active (has CSS class 'active' which
        # sets opacity: 0.85 and stroke: var(--accent) via CSS rule
        # `.receipt-overlay rect.active`)
        assert field in active, (
            f"Field '{field}' should be highlighted at t={seek_time:.2f}s "
            f"(range {start:.2f}-{end:.2f}s) but active fields are: {active}"
        )

        # No OTHER field should be active (except same-name duplicates like
        # bank_account which has 2 rects)
        unexpected = [f for f in active if f != field]
        assert not unexpected, (
            f"At t={seek_time:.2f}s, field '{field}' should be the only "
            f"highlight, but these are also active: {unexpected}"
        )

    def test_no_highlight_before_tui(self, browser_page, field_ranges):
        """Before TUI starts, no field should be highlighted."""
        if not field_ranges:
            pytest.skip("No field ranges")

        # Seek to 1 second before the first field marker
        first_field_time = field_ranges[0][1]
        seek_time = max(0, first_field_time - 1.0)

        result = _seek_and_check(browser_page, seek_time)
        active = result.get("active_fields", [])

        assert not active, (
            f"No field should be highlighted at t={seek_time:.2f}s "
            f"(before TUI starts at {first_field_time:.2f}s), "
            f"but found: {active}"
        )

    def test_field_not_highlighted_outside_range(
        self, browser_page, field_ranges
    ):
        """Spot-check: 'date' field should NOT be active during 'shop_name'."""
        date_range = [r for r in field_ranges if r[0] == "date"]
        shop_range = [r for r in field_ranges if r[0] == "shop_name"]

        if not date_range or not shop_range:
            pytest.skip("Missing date or shop_name markers")

        # Seek to middle of shop_name range
        shop_start, shop_end = shop_range[0][1], shop_range[0][2]
        seek_time = (shop_start + shop_end) / 2

        result = _seek_and_check(browser_page, seek_time)
        active = result.get("active_fields", [])

        assert "date" not in active, (
            f"'date' should NOT be highlighted at t={seek_time:.2f}s "
            f"(during shop_name range {shop_start:.2f}-{shop_end:.2f}s)"
        )
        assert "shop_name" in active, (
            f"'shop_name' should be highlighted at t={seek_time:.2f}s "
            f"but active fields are: {active}"
        )


class TestHighlightTransitions:
    """Verify field-to-field transitions happen at the right time."""

    def test_transition_boundary(self, browser_page, field_ranges):
        """Just before and after each transition, the correct field is active."""  # noqa: E501
        # Only test transitions between fields that have overlay rects
        highlightable = set(ALL_FIELDS)
        testable = [r for r in field_ranges if r[0] in highlightable]

        epsilon = 0.05  # 50ms before/after boundary
        failures = []

        # Build the full (unfiltered) field list to detect gaps
        all_tui_fields = [r for r in field_ranges if r[3].startswith("tui_")]

        for i in range(len(testable) - 1):
            curr_field, curr_start, curr_end, _ = testable[i]
            next_field, next_start, _, _ = testable[i + 1]

            # Check if there's a non-highlightable field between these two.
            # If so, skip the "just before next" check because a field
            # without a rect is active during that gap.
            gap_fields = [
                f
                for f in all_tui_fields
                if f[1] > curr_start
                and f[1] < next_start
                and f[0] not in highlightable
            ]

            if not gap_fields:
                # Direct transition: just before next, current should be active
                t_before = next_start - epsilon
                result_before = _seek_and_check(browser_page, t_before)
                active_before = result_before.get("active_fields", [])

                if curr_field not in active_before:
                    failures.append(
                        f"t={t_before:.2f}s (just before {next_field}): "
                        f"expected '{curr_field}' active, got {active_before}"
                    )

            # Just after transition: next field should be active
            t_after = next_start + epsilon
            result_after = _seek_and_check(browser_page, t_after)
            active_after = result_after.get("active_fields", [])

            if next_field not in active_after:
                failures.append(
                    f"t={t_after:.2f}s (just after {next_field} start): "
                    f"expected '{next_field}' active, got {active_after}"
                )

        if failures:
            pytest.fail(
                f"{len(failures)} transition boundary failures:\n"
                + "\n".join(failures)
            )


# ---------------------------------------------------------------------------
# Cast ground truth: the committed sidecar must be exactly what the cast says
# ---------------------------------------------------------------------------
import importlib.util  # noqa: E402
import sys  # noqa: E402

import yaml  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "hp_markers", PROJECT_ROOT / "gifs" / "automation" / "markers.py"
)
assert _spec is not None and _spec.loader is not None
hp_markers = importlib.util.module_from_spec(_spec)
sys.modules["hp_markers"] = hp_markers
_spec.loader.exec_module(hp_markers)

IDLE_LIMIT = float(
    (
        yaml.safe_load((PROJECT_ROOT / "gifs" / "gif_config.yaml").read_text())
        or {}
    )
    .get("rendering", {})
    .get("idle_time_limit", 2)
)


def _recorded_scenarios() -> list:
    found = []
    for manifest_path in sorted((PROJECT_ROOT / "scenarios").glob("us_*.yaml")):
        manifest = yaml.safe_load(manifest_path.read_text())
        recording = manifest.get("recording")
        if recording:
            found.append((manifest["id"], recording))
    return found


SCENARIOS = _recorded_scenarios()


class TestCastGroundTruth:
    """The sidecar is a pure function of the cast; typing stays in focus."""

    @pytest.mark.parametrize(
        "scenario_id,recording", SCENARIOS, ids=[s[0] for s in SCENARIOS]
    )
    def test_sidecar_matches_cast(self, scenario_id, recording):
        demo = recording["demo_dir"]
        out = PROJECT_ROOT / "gifs" / demo / "output"
        cast = PROJECT_ROOT / "gifs" / demo / "recordings" / f"{demo}.cast"
        gif = out / f"{demo}.gif"
        sidecar_path = out / f"{demo}_markers.json"
        if not (cast.exists() and gif.exists()):
            pytest.skip(f"{scenario_id}: no local recording ({cast.name})")
        committed = json.loads(sidecar_path.read_text())
        rebuilt = hp_markers.build_sidecar(
            cast_path=cast,
            gif_path=gif,
            tui_node=recording["tui_node"],
            idle_limit=IDLE_LIMIT,
            run_fingerprint=committed.get("run_fingerprint"),
        )
        assert rebuilt == committed, (
            f"{scenario_id}: {sidecar_path.name} is not what the cast says; "
            "re-run gifs/scripts/record_scenario.sh or markers.py"
        )

    @pytest.mark.parametrize(
        "scenario_id,recording", SCENARIOS, ids=[s[0] for s in SCENARIOS]
    )
    def test_driver_typed_inside_the_focused_question(
        self, scenario_id, recording
    ):
        demo = recording["demo_dir"]
        cast = PROJECT_ROOT / "gifs" / demo / "recordings" / f"{demo}.cast"
        if not cast.exists():
            pytest.skip(f"{scenario_id}: no local recording ({cast.name})")
        _, events = hp_markers.parse_cast(cast_path=cast)
        checked = hp_markers.check_typing_within_focus(events=events)
        assert checked > 0, (
            f"{scenario_id}: the cast carries no driver typing markers; "
            "record with the marker-driven driver"
        )
