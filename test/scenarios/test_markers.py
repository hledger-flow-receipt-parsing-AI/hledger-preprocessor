"""Unit tests for the cast → sidecar marker builder (no recording needed)."""

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
# Loaded by path: gifs.automation imports pexpect at package level.
_spec = importlib.util.spec_from_file_location(
    "markers", REPO_ROOT / "gifs" / "automation" / "markers.py"
)
assert _spec is not None and _spec.loader is not None
markers = importlib.util.module_from_spec(_spec)
sys.modules["markers"] = markers
_spec.loader.exec_module(markers)

FOCUS = "\x1b]9999;hp-focus={}\x07"
NODE = "\x1b]9999;hp-node={}\x07"


def test_rendered_times_cap_each_gap() -> None:
    events = [(0.0, "a"), (1.0, "b"), (9.0, "c"), (9.5, "d")]
    assert markers.rendered_times(events=events, idle_limit=2.0) == [
        0.0,
        1.0,
        3.0,
        3.5,
    ]


def test_markers_are_timed_at_their_event_and_first_occurrence_wins() -> None:
    events = [
        (0.0, "@@NODE:img_x@@"),
        (1.0, NODE.format("tui_x") + FOCUS.format("date")),
        (2.0, FOCUS.format("category")),
        (3.0, FOCUS.format("date")),  # re-focus: must not move the marker
    ]
    rendered = markers.rendered_times(events=events, idle_limit=5.0)
    found, source = markers.extract_markers(
        events=events, rendered=rendered, tui_node="tui_x"
    )
    assert source == "focus"
    assert found == {
        "img_x": 0.0,
        "tui_x": 1.0,
        "tui_x__date": 1.0,
        "tui_x__category": 2.0,
    }


def test_marker_split_over_two_events_is_still_found() -> None:
    """The PTY may chunk a redraw burst in the middle of an OSC marker."""
    whole = FOCUS.format("date")
    head, tail = whole[:12], whole[12:]
    events = [
        (0.0, "redraw..." + head),
        (0.001, tail + "more"),
        (2.0, FOCUS.format("is_withdrawal")),
    ]
    rendered = markers.rendered_times(events=events, idle_limit=5.0)
    found, _ = markers.extract_markers(
        events=events, rendered=rendered, tui_node="tui_x"
    )
    assert found["tui_x__date"] == 0.0
    assert found["tui_x__is_withdrawal"] == 2.0


def test_driver_markers_only_when_the_tui_emitted_none() -> None:
    drv = "\x1b]9999;hp-drv={}\x07"
    events = [(0.0, drv.format("date")), (1.0, drv.format("category"))]
    rendered = markers.rendered_times(events=events, idle_limit=5.0)
    found, source = markers.extract_markers(
        events=events, rendered=rendered, tui_node="tui_x"
    )
    assert source == "driver"
    assert found == {"tui_x__date": 0.0, "tui_x__category": 1.0}
    events.append((2.0, FOCUS.format("date")))
    rendered = markers.rendered_times(events=events, idle_limit=5.0)
    found, source = markers.extract_markers(
        events=events, rendered=rendered, tui_node="tui_x"
    )
    assert source == "focus"
    assert found == {"tui_x__date": 2.0}


DRV = "\x1b]9999;hp-drv={}\x07"


def test_typing_inside_the_focused_question_passes() -> None:
    events = [
        (0.0, FOCUS.format("date")),
        (0.5, DRV.format("date")),
        (3.0, FOCUS.format("category") + DRV.format("category")),
    ]
    assert markers.check_typing_within_focus(events=events) == 2


def test_typing_into_another_question_is_an_error() -> None:
    import pytest

    events = [
        (0.0, FOCUS.format("date")),
        (0.5, DRV.format("date")),
        (1.0, DRV.format("category")),  # keyed in before the TUI moved on
        (3.0, FOCUS.format("category")),
    ]
    with pytest.raises(ValueError, match="typed 'category' while"):
        markers.check_typing_within_focus(events=events)


def test_no_focus_markers_means_nothing_to_check() -> None:
    events = [(0.0, DRV.format("date")), (1.0, DRV.format("category"))]
    assert markers.check_typing_within_focus(events=events) == 0
