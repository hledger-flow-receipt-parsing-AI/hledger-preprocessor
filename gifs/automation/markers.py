"""Build a demo's marker sidecar from its asciinema ``.cast`` recording.

The cast is the single source of timing.  Three kinds of markers travel in the
recorded terminal stream:

* ``@@NODE:<node_id>@@`` — DAG node markers printed by the demo driver outside
  the TUI (dim, visible) and ``ESC ] 9999 ; hp-node=<node_id> BEL`` — the
  invisible variant used while urwid owns the screen;
* ``ESC ] 9999 ; hp-focus=<question_id> BEL`` — emitted by the TUI itself
  (tui-image-labeller, ``TUI_LABELLER_FOCUS_MARKERS=1``) every time the focused
  question changes.  This is the receipt-highlight timeline;
* ``ESC ] 9999 ; hp-drv=<question_id> BEL`` — the driver's fallback for an
  uninstrumented TUI (approximate: emitted when the driver starts typing);
* ``ESC ] 9999 ; hp-step=<step_id> BEL`` — a step of a terminal session
  starts (gifs/automation/session_driver.py); it becomes the marker
  ``step__<step_id>``, the caption timeline of the session's video.

Rendered time: agg caps every inter-event gap at ``--idle-time-limit`` (the
same value asciinema recorded with) and appends a last-frame hold, so

    rendered[i] = rendered[i-1] + min(t[i] - t[i-1], idle_limit)
    gif_total   = rendered[-1] + last_frame_hold

The builder checks that equality against the GIF's real frame durations and
FAILS when it does not hold instead of rescaling the timeline — the historical
sidecars drifted by seconds because they were stretched to fit.

Sidecar schema (consumed by user_stories/dag/generate_site.py)::

    {"markers": {"<node_id>": 12.3, "<tui_node>__<question_id>": 15.0, ...},
     "total_duration": 59.1, "run_fingerprint": "abc...", "source": "focus"}
"""

from __future__ import annotations

import argparse
import bisect
import json
import re
from pathlib import Path
from typing import Any

NODE_RE = re.compile(r"@@NODE:(\w+)@@")
HIDDEN_NODE_RE = re.compile(r"\x1b\]9999;hp-node=(\w+)\x07")
FOCUS_RE = re.compile(r"\x1b\]9999;hp-focus=(\w+)\x07")
DRIVER_RE = re.compile(r"\x1b\]9999;hp-drv=(\w+)\x07")
STEP_RE = re.compile(r"\x1b\]9999;hp-step=(\w+)\x07")

# agg's default --last-frame-duration.
DEFAULT_LAST_FRAME_HOLD = 3.0
# Allowed difference between the computed timeline and the GIF's real length.
TIMELINE_TOLERANCE = 0.15


def parse_cast(
    *, cast_path: Path
) -> tuple[dict[str, Any], list[tuple[float, str]]]:
    """Return the cast header and the ``(time, data)`` output events."""
    events: list[tuple[float, str]] = []
    with open(cast_path, encoding="utf-8") as f:
        header = json.loads(f.readline())
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if len(row) >= 3 and row[1] == "o":
                events.append((float(row[0]), str(row[2])))
    return header, events


def rendered_times(
    *, events: list[tuple[float, str]], idle_limit: float
) -> list[float]:
    """Cumulative rendered time per event with gaps capped at *idle_limit*."""
    rendered: list[float] = []
    previous = 0.0
    total = 0.0
    for raw_time, _data in events:
        total += min(max(raw_time - previous, 0.0), idle_limit)
        rendered.append(total)
        previous = raw_time
    return rendered


def gif_total_duration(*, gif_path: Path) -> float:
    """Sum of the GIF's frame durations in seconds (the real video length)."""
    from PIL import Image

    total_ms = 0
    with Image.open(gif_path) as img:
        try:
            while True:
                total_ms += int(img.info.get("duration", 100))
                img.seek(img.tell() + 1)
        except EOFError:
            pass
    return total_ms / 1000.0


def extract_markers(
    *,
    events: list[tuple[float, str]],
    rendered: list[float],
    tui_node: str,
) -> tuple[dict[str, float], str]:
    """``({marker_id: rendered_time}, source)`` — first occurrence wins.

    Focus/driver markers become ``<tui_node>__<question_id>``.  TUI focus
    markers are preferred; driver markers are used only when the TUI emitted
    none (``source`` says which).

    The regexes run over the concatenated output stream, not per event: the
    PTY chunks a burst of output arbitrarily, so a marker written right after
    a full-screen redraw (typically the very first focus marker) can be split
    over two cast events.  A match is timed at the event where it starts.
    """
    stream = "".join(data for _, data in events)
    starts: list[int] = []
    offset = 0
    for _, data in events:
        starts.append(offset)
        offset += len(data)

    def time_at(position: int) -> float:
        return round(rendered[bisect.bisect_right(starts, position) - 1], 2)

    markers: dict[str, float] = {}
    focus: dict[str, float] = {}
    driver: dict[str, float] = {}
    for regex, target, prefix in (
        (NODE_RE, markers, ""),
        (HIDDEN_NODE_RE, markers, ""),
        (STEP_RE, markers, "step__"),
        (FOCUS_RE, focus, f"{tui_node}__"),
        (DRIVER_RE, driver, f"{tui_node}__"),
    ):
        for m in regex.finditer(stream):
            target.setdefault(prefix + m.group(1), time_at(m.start()))
    if focus:
        markers.update(focus)
        return markers, "focus"
    markers.update(driver)
    return markers, "driver" if driver else "nodes-only"


def check_typing_within_focus(*, events: list[tuple[float, str]]) -> int:
    """Every ``hp-drv=<id>`` (driver starts typing *id*) must come while the
    TUI's latest ``hp-focus`` is that same *id*.

    Returns the number of checked driver markers; raises ``ValueError`` with
    the first violation.  Nothing is checked when the TUI emitted no focus
    markers (uninstrumented TUI, driver markers are then the only timeline).
    """
    stream = "".join(data for _, data in events)
    if not FOCUS_RE.search(stream):
        return 0
    timeline = sorted(
        [(m.start(), "focus", m.group(1)) for m in FOCUS_RE.finditer(stream)]
        + [(m.start(), "drv", m.group(1)) for m in DRIVER_RE.finditer(stream)]
    )
    focused: str | None = None
    checked = 0
    for _, kind, question_id in timeline:
        if kind == "focus":
            focused = question_id
        elif question_id != focused:
            raise ValueError(
                f"the driver typed {question_id!r} while the TUI focused "
                f"{focused!r}; the recording is out of step with the TUI"
            )
        else:
            checked += 1
    return checked


def build_sidecar(
    *,
    cast_path: Path,
    gif_path: Path,
    tui_node: str,
    idle_limit: float | None = None,
    last_frame_hold: float = DEFAULT_LAST_FRAME_HOLD,
    run_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Build the sidecar dict; raise ``ValueError`` when the GIF length
    contradicts the computed timeline (never rescale)."""
    header, events = parse_cast(cast_path=cast_path)
    if idle_limit is None:
        idle_limit = float(header.get("idle_time_limit") or 5.0)
    if not events:
        raise ValueError(f"{cast_path} contains no output events")
    rendered = rendered_times(events=events, idle_limit=idle_limit)
    computed_total = rendered[-1] + last_frame_hold
    gif_total = gif_total_duration(gif_path=gif_path)
    if abs(gif_total - computed_total) > TIMELINE_TOLERANCE:
        raise ValueError(
            f"GIF length {gif_total:.2f}s does not match the cast timeline "
            f"{computed_total:.2f}s (idle limit {idle_limit}s + hold "
            f"{last_frame_hold}s). Record and render with the same "
            "--idle-time-limit; do not rescale markers to fit."
        )
    check_typing_within_focus(events=events)
    markers, source = extract_markers(
        events=events, rendered=rendered, tui_node=tui_node
    )
    sidecar: dict[str, Any] = {
        "markers": markers,
        "total_duration": round(gif_total, 2),
        "source": source,
    }
    if run_fingerprint:
        sidecar["run_fingerprint"] = run_fingerprint
    return sidecar


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cast", required=True, type=Path)
    parser.add_argument("--gif", required=True, type=Path)
    parser.add_argument(
        "--tui-node",
        default="tui",
        help="e.g. tui_atm_100gbp (prefix of the question markers)",
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--idle-limit", type=float, default=None)
    parser.add_argument(
        "--last-frame-hold", type=float, default=DEFAULT_LAST_FRAME_HOLD
    )
    parser.add_argument("--fingerprint", default=None)
    args = parser.parse_args(argv)
    sidecar = build_sidecar(
        cast_path=args.cast,
        gif_path=args.gif,
        tui_node=args.tui_node,
        idle_limit=args.idle_limit,
        last_frame_hold=args.last_frame_hold,
        run_fingerprint=args.fingerprint,
    )
    args.out.write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    print(
        f"  {len(sidecar['markers'])} markers ({sidecar['source']}), "
        f"{sidecar['total_duration']}s -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
