"""Flows ("routes"): the ways a person goes through the user stories.

``user_flows.yaml`` lists, per situation (starting from nothing, the monthly
round, a new laptop after a loss, ...), the steps a person takes in order and
the story that shows each step in detail.  This module loads and checks that
file and renders:

* the route cards of the landing page (``routes_block_html``),
* the thin bar of routes on top of every page (``topbar_html``),
* the "Part of the route" line of a story page (``story_routes_html``),
* one page per flow (``write_flow_pages``): the route as a picture, then one
  card per step with its command and, when the step's story has a recording,
  the clip of that step,
* the stylesheet and the small script of those pages.

``generate_site.py`` owns the site (head, top bar, video and marker lookup)
and hands those in; nothing here imports it.

A step's clip is cut out of its story's recording by markers, never by typed
times: ``video_from`` names a marker of the recording's sidecar
(``step__<id>`` of a recorded session, or a node id) and the clip ends at the
next ``step__`` marker or at ``video_to``.  A marker the sidecar does not
have gives the whole recording and a warning; ``test/site/test_flows.py``
fails on it.
"""

from __future__ import annotations

import copy
import re
import shlex
import shutil
import subprocess  # nosec B404 - ffmpeg, for the poster frames
import textwrap
from pathlib import Path
from typing import Any, Callable

import yaml
from route_car import (
    copy_route_car_art,
    has_route_car,
    route_car_css,
    route_car_html,
)
from typeguard import typechecked

FLOWS_FILE = Path(__file__).parent / "user_flows.yaml"

FLOW_KEYS = {"id", "title", "who", "goal", "colour", "steps"}
STEP_KEYS = {
    "title",
    "what",
    "command",
    "snippet",
    "snippet_file",
    "story",
    "video_from",
    "video_to",
    "outside",
    "by",
    # A receipt picture beside the step's text (a file of
    # gifs/assets/receipts); by default the receipt of the step's story.
    "receipt",
}
# Who does a step, in the order of the lanes of the route picture.
KINDS = ("outside", "you", "program")
KIND_LANE = {
    "outside": "Outside the program",
    "you": "You, by hand",
    "program": "The program",
}
KIND_CHIP = {
    "outside": "outside the program",
    "you": "you, by hand",
    "program": "the program",
}
# A command that starts with one of these runs the program (or the
# bookkeeping program under it).
PROGRAM_COMMANDS = ("hledger_preprocessor", "python -m hledger_ai", "hledger")
STEP_MARKER_PREFIX = "step__"

_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_COLOUR_RE = re.compile(r"#[0-9a-fA-F]{6}")


# ---------------------------------------------------------------------------
# Loading and checking
# ---------------------------------------------------------------------------
@typechecked
def flow_problems(*, data: Any) -> list[str]:
    """Everything wrong with the content of a flows file ([] when fine)."""
    problems: list[str] = []
    if not isinstance(data, dict) or not isinstance(data.get("flows"), list):
        return ["the file must hold a list under the key 'flows'"]
    seen: set[str] = set()
    for i, flow in enumerate(data["flows"]):
        if not isinstance(flow, dict):
            problems.append(f"flow {i + 1} is not a mapping")
            continue
        name = str(flow.get("id", f"flow {i + 1}"))
        for key in sorted(set(flow) - FLOW_KEYS):
            problems.append(f"{name}: unknown key {key!r}")
        for key in ("id", "title", "who", "goal", "colour"):
            if not isinstance(flow.get(key), str) or not flow[key].strip():
                problems.append(f"{name}: {key} is missing")
        if isinstance(flow.get("id"), str):
            if not _ID_RE.fullmatch(flow["id"]):
                problems.append(f"{name}: id must be lower case with dashes")
            if flow["id"] in seen:
                problems.append(f"{name}: id is used twice")
            seen.add(flow["id"])
        if isinstance(flow.get("colour"), str) and not _COLOUR_RE.fullmatch(
            flow["colour"]
        ):
            problems.append(f"{name}: colour must look like #1a2b3c")
        steps = flow.get("steps")
        if not isinstance(steps, list) or not steps:
            problems.append(f"{name}: steps is missing or empty")
            continue
        for j, step in enumerate(steps):
            problems += _step_problems(step=step, where=f"{name} step {j + 1}")
    return problems


@typechecked
def _step_problems(*, step: Any, where: str) -> list[str]:
    if not isinstance(step, dict):
        return [f"{where} is not a mapping"]
    problems = [
        f"{where}: unknown key {key!r}" for key in sorted(set(step) - STEP_KEYS)
    ]
    for key in ("title", "what"):
        if not isinstance(step.get(key), str) or not step[key].strip():
            problems.append(f"{where}: {key} is missing")
    for key in ("command", "snippet", "snippet_file", "story"):
        if key in step and (
            not isinstance(step[key], str) or not step[key].strip()
        ):
            problems.append(f"{where}: {key} is empty")
    if "outside" in step and not isinstance(step["outside"], bool):
        problems.append(f"{where}: outside must be true or false")
    if "by" in step and step["by"] not in KINDS:
        problems.append(f"{where}: by must be one of {', '.join(KINDS)}")
    if step.get("outside") and step.get("by", "outside") != "outside":
        problems.append(f"{where}: outside and by contradict each other")
    if ("snippet" in step) != ("snippet_file" in step):
        problems.append(f"{where}: snippet and snippet_file go together")
    if "video_from" in step and "story" not in step:
        problems.append(f"{where}: video_from needs a story")
    if "video_to" in step and "video_from" not in step:
        problems.append(f"{where}: video_to needs video_from")
    return problems


@typechecked
def load_flows(*, path: Path = FLOWS_FILE) -> list[dict[str, Any]]:
    """The flows of *path*, checked; ``ValueError`` names every problem."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    problems = flow_problems(data=data)
    if problems:
        raise ValueError(f"{path.name}:\n  " + "\n  ".join(problems))
    return list(data["flows"])


@typechecked
def step_kind(*, step: dict[str, Any]) -> str:
    """Who does the step: ``outside``, ``you`` or ``program``."""
    if step.get("by"):
        return str(step["by"])
    if step.get("outside"):
        return "outside"
    command = str(step.get("command", "")).strip()
    if any(command.startswith(start) for start in PROGRAM_COMMANDS):
        return "program"
    return "you"


@typechecked
def command_lines(*, step: dict[str, Any]) -> list[str]:
    """The step's command, one entry per command line."""
    return [
        line.strip()
        for line in str(step.get("command", "")).splitlines()
        if line.strip()
    ]


@typechecked
def program_invocations(
    *, flows: list[dict[str, Any]], program: str
) -> list[tuple[str, list[str]]]:
    """``(where, arguments)`` of every command line that runs *program*
    (``hledger_preprocessor`` or ``python -m hledger_ai``), for checking the
    arguments against that program's own argument parser."""
    start = shlex.split(program)
    found: list[tuple[str, list[str]]] = []
    for flow in flows:
        for i, step in enumerate(flow["steps"], start=1):
            for line in command_lines(step=step):
                tokens = shlex.split(line)
                if tokens[: len(start)] == start:
                    found.append(
                        (f"{flow['id']} step {i}", tokens[len(start) :])
                    )
    return found


# ---------------------------------------------------------------------------
# Joining the flows with the stories and their recordings
# ---------------------------------------------------------------------------
@typechecked
def clip_bounds(
    *,
    markers: dict[str, float],
    video_from: str | None,
    video_to: str | None,
) -> tuple[float | None, float | None]:
    """``(start, end)`` of a step's clip in its story's recording.

    ``end`` is ``video_to`` when given; else, for a session step, the next
    ``step__`` marker of the recording; else the recording plays on.  Both
    are ``None`` when the recording has no marker *video_from*.
    """
    if not video_from or video_from not in markers:
        return None, None
    start = float(markers[video_from])
    if video_to:
        end = markers.get(video_to)
        return start, float(end) if end is not None else None
    if video_from.startswith(STEP_MARKER_PREFIX):
        later = sorted(
            float(t)
            for key, t in markers.items()
            if key.startswith(STEP_MARKER_PREFIX) and float(t) > start
        )
        return start, later[0] if later else None
    return start, None


@typechecked
def prepare_flows(
    *,
    flows: list[dict[str, Any]],
    stories: list[dict[str, Any]],
    say: Callable[..., str],
    video_for: Callable[[dict[str, Any]], Path | None],
    markers_for: Callable[[dict[str, Any]], dict[str, float]],
    warn: Callable[[str], None] = print,
    receipts_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """The flows ready to render: texts in plain words (``say``), each step
    with its kind, its story's title and status, the clip of its story's
    recording and, for a step about a receipt, the picture of that receipt
    (the step's own ``receipt``, else its story's; a file of *receipts_dir*).

    *stories* are the stories that have a page.  A step whose story is not
    among them keeps its text and loses its link (with a warning).
    """
    by_id = {s["id"]: s for s in stories}
    out = copy.deepcopy(flows)
    for number, flow in enumerate(out, start=1):
        flow["n"] = number
        for key in ("title", "who", "goal"):
            flow[key] = say(text=flow[key])
        shown: dict[tuple[str, float | None], int] = {}
        for n, step in enumerate(flow["steps"], start=1):
            step["n"] = n
            step["kind"] = step_kind(step=step)
            step["title"] = say(text=step["title"])
            step["what"] = say(text=step["what"])
            own_receipt = step.get("receipt")
            step.update(
                receipt=None,
                story_title=None,
                story_status=None,
                video=None,
                video_path=None,
                is_gif=False,
                clip_from=None,
                clip_to=None,
                clip_shown_in=None,
                poster=None,
            )
            story = by_id.get(step.get("story", ""))
            if step.get("story") and story is None:
                warn(
                    f"  warning: flow {flow['id']} step {n}: no story page"
                    f" for {step['story']}"
                )
                step["story"] = None
            receipt = own_receipt or (story or {}).get("receipt_image")
            if receipt and receipts_dir is not None:
                if (receipts_dir / str(receipt)).exists():
                    step["receipt"] = str(receipt)
                else:
                    warn(
                        f"  warning: flow {flow['id']} step {n}: no receipt"
                        f" picture {receipt}"
                    )
            elif receipt:
                step["receipt"] = str(receipt)
            if story is None:
                continue
            step["story_title"] = story.get("title", "")
            step["story_status"] = story.get("status")
            video = video_for(story)
            if video is None:
                continue
            markers = markers_for(story)
            start, end = clip_bounds(
                markers=markers,
                video_from=step.get("video_from"),
                video_to=step.get("video_to"),
            )
            if step.get("video_from") and start is None:
                warn(
                    f"  warning: flow {flow['id']} step {n}: the recording"
                    f" of {step['story']} has no marker"
                    f" {step['video_from']}; showing all of it"
                )
            clip = (video.name, start)
            if clip in shown:
                step["clip_shown_in"] = shown[clip]
                continue
            shown[clip] = n
            step.update(
                video=video.name,
                video_path=str(video),
                is_gif=video.suffix.lower() == ".gif",
                clip_from=start,
                clip_to=end,
            )
        flow["videos"] = sum(1 for s in flow["steps"] if s["video"])
    return out


@typechecked
def flows_of_story(
    *, flows: list[dict[str, Any]], story_id: str
) -> list[dict[str, Any]]:
    """The flows that pass *story_id*, in file order."""
    return [
        flow
        for flow in flows
        if any(step.get("story") == story_id for step in flow["steps"])
    ]


# ---------------------------------------------------------------------------
# Small HTML pieces
# ---------------------------------------------------------------------------
@typechecked
def _esc(text: Any) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@typechecked
def _clock(seconds: float) -> str:
    whole = int(round(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


@typechecked
def _steps_word(count: int) -> str:
    return f"{count} step" + ("" if count == 1 else "s")


@typechecked
def topbar_html(
    *,
    flows: list[dict[str, Any]],
    current_flow_id: str | None = None,
    related_flow_ids: tuple[str, ...] = (),
) -> str:
    """The thin bar on top of every page: the name of the site and the
    routes, the one being read marked (on a story page: the routes that
    story is a step of).  ``{INDEX_PATH}`` and ``{FLOWS_PATH}`` are filled
    in by the page it is put on."""
    html = (
        '<nav class="topbar" aria-label="Routes">\n'
        '<a class="topbar-home" href="{INDEX_PATH}">hledger-preprocessor</a>\n'
        '<ul class="topbar-routes">\n'
    )
    for flow in flows:
        classes, current = [], ""
        if flow["id"] == current_flow_id:
            classes.append("active")
            current = ' aria-current="page"'
        elif flow["id"] in related_flow_ids:
            classes.append("related")
        class_attr = f' class="{" ".join(classes)}"' if classes else ""
        html += (
            f'<li><a href="{{FLOWS_PATH}}/{flow["id"]}.html"{class_attr}'
            f'{current} style="--flow:{_esc(flow["colour"])}">'
            '<span class="topbar-dot"></span>'
            f'{_esc(flow["title"])}</a></li>\n'
        )
    return html + "</ul>\n</nav>\n"


@typechecked
def mini_route_svg(*, flow: dict[str, Any]) -> str:
    """The route as a row of dots, for a route card."""
    steps = flow["steps"]
    gap, pad, mid = 22, 10, 11
    width = pad * 2 + gap * (len(steps) - 1)
    lane_y = {"outside": mid - 5, "you": mid, "program": mid + 5}
    points = [
        (pad + i * gap, lane_y[step["kind"]]) for i, step in enumerate(steps)
    ]
    line = " ".join(f"{x},{y}" for x, y in points)
    dots = "".join(
        f'<circle class="mini-stop kind-{step["kind"]}" cx="{x}" cy="{y}"'
        ' r="4.5"/>'
        for (x, y), step in zip(points, steps)
    )
    return (
        f'<svg class="route-mini" viewBox="0 0 {width} 22"'
        ' preserveAspectRatio="xMinYMid meet" aria-hidden="true">'
        f'<polyline class="route-line" points="{line}"/>{dots}</svg>'
    )


@typechecked
def routes_block_html(*, flows: list[dict[str, Any]]) -> str:
    """The route cards of the landing page (links relative to it)."""
    if not flows:
        return ""
    html = '<section class="routes">\n<h2>Pick a route</h2>\n'
    html += (
        '<p class="routes-lead">A route is one situation you may be in,'
        " and the steps that get you through it, in order. Each step shows"
        " what you type and a recording of the real program.</p>\n"
    )
    html += '<div class="route-cards">\n'
    for flow in flows:
        videos = flow.get("videos", 0)
        recorded = f" · {videos} recorded" if videos else ""
        html += (
            f'<a class="route-card" href="flows/{flow["id"]}.html"'
            f' style="--flow:{_esc(flow["colour"])}">\n'
            f'<span class="route-card-title">{_esc(flow["title"])}</span>\n'
            f'<span class="route-card-who">{_esc(flow["who"])}</span>\n'
            f"{mini_route_svg(flow=flow)}\n"
            '<span class="route-card-meta">'
            f'<span>{_steps_word(len(flow["steps"]))}{recorded}</span>'
            "<span>Follow this route →</span></span>\n"
            "</a>\n"
        )
    html += "</div>\n</section>\n"
    return html


@typechecked
def story_routes_html(*, flows: list[dict[str, Any]], story_id: str) -> str:
    """ "Part of the route ..." for a story page ("" when in no flow)."""
    passing = flows_of_story(flows=flows, story_id=story_id)
    if not passing:
        return ""
    links = ", ".join(
        f'<a href="../flows/{flow["id"]}.html">{_esc(flow["title"])}</a>'
        for flow in passing
    )
    word = "route" if len(passing) == 1 else "routes"
    return f'<div class="story-routes">Part of the {word}: {links}</div>\n'


# ---------------------------------------------------------------------------
# The route picture
# ---------------------------------------------------------------------------
@typechecked
def _wrapped(*, text: str, width: int, lines: int) -> list[str]:
    parts = textwrap.wrap(text, width=max(width, 6), break_long_words=False)
    if len(parts) > lines:
        parts = parts[:lines]
        parts[-1] = parts[-1].rstrip(" ,;:") + "…"
    return parts


@typechecked
def route_svg(*, flow: dict[str, Any]) -> str:
    """The flow as a line of numbered stops over three lanes (outside the
    program / you / the program), each stop linked to its step card."""
    steps = flow["steps"]
    total_w, label_w, lane_h, top = 1100.0, 148.0, 44.0, 8.0
    spacing = (total_w - label_w - 12) / len(steps)
    lane_y = {kind: top + lane_h * (i + 0.5) for i, kind in enumerate(KINDS)}
    lanes_bottom = top + lane_h * len(KINDS)
    title_y = lanes_bottom + 22
    line_h, max_lines = 14.0, 4
    chars = int(spacing / 6.3)
    titles = [
        _wrapped(text=step["title"], width=chars, lines=max_lines)
        for step in steps
    ]
    height = title_y + line_h * max(len(t) for t in titles) + 2

    svg = (
        f'<svg class="route-svg" viewBox="0 0 {total_w:.0f} {height:.0f}"'
        ' role="img"'
        f' aria-label="The {len(steps)} steps of this route, in order">\n'
    )
    for kind in KINDS:
        y = lane_y[kind] - lane_h / 2 + 2
        svg += (
            f'<rect class="route-lane" x="0" y="{y:.1f}"'
            f' width="{total_w:.0f}" height="{lane_h - 4:.1f}" rx="6"/>\n'
            f'<text class="route-lane-label" x="10" y="{lane_y[kind]:.1f}"'
            f' dominant-baseline="central">{_esc(KIND_LANE[kind])}</text>\n'
        )
    xs = [label_w + spacing * (i + 0.5) for i in range(len(steps))]
    points = " ".join(
        f"{x:.1f},{lane_y[step['kind']]:.1f}" for x, step in zip(xs, steps)
    )
    svg += f'<polyline class="route-line" points="{points}"/>\n'
    for x, step, lines in zip(xs, steps, titles):
        y = lane_y[step["kind"]]
        svg += (
            f'<a href="#step-{step["n"]}" class="route-stop'
            f' kind-{step["kind"]}">\n'
            f'<title>Step {step["n"]}: {_esc(step["title"])}</title>\n'
            f'<line class="route-guide" x1="{x:.1f}" y1="{y + 15:.1f}"'
            f' x2="{x:.1f}" y2="{title_y - 13:.1f}"/>\n'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13"/>\n'
            f'<text class="route-num" x="{x:.1f}" y="{y:.1f}">'
            f'{step["n"]}</text>\n'
            f'<text class="route-stop-title" x="{x:.1f}" y="{title_y:.1f}">'
        )
        for i, line in enumerate(lines):
            dy = 0 if i == 0 else line_h
            svg += f'<tspan x="{x:.1f}" dy="{dy:.0f}">{_esc(line)}</tspan>'
        svg += "</text>\n</a>\n"
    return svg + "</svg>\n"


# ---------------------------------------------------------------------------
# The flow page
# ---------------------------------------------------------------------------
@typechecked
def _code_box(*, label: str, code: str) -> str:
    return (
        '<div class="flow-code">\n'
        f'<span class="flow-code-label">{_esc(label)}</span>\n'
        f"<pre><code>{_esc(code.rstrip())}</code></pre>\n"
        "</div>\n"
    )


@typechecked
def _badge(*, status: str | None) -> str:
    if status == "NOT YET IMPLEMENTED":
        return ' <span class="badge badge-not-impl">planned</span>'
    if status == "WONTFIX":
        return ' <span class="badge badge-wontfix">will not be built</span>'
    return ""


@typechecked
def _media_html(*, step: dict[str, Any], media_base: str) -> tuple[str, str]:
    """``(player, note)``: the recording of the step for beside its text,
    and the line under the text that says what the recording is (or why
    there is none)."""
    if not step.get("story"):
        return "", ""
    title = _esc(step["story_title"])
    if step["clip_shown_in"]:
        return (
            "",
            (
                '<p class="flow-clip-note">Recorded together with step'
                f' <a href="#step-{step["clip_shown_in"]}">'
                f'{step["clip_shown_in"]}</a>.</p>\n'
            ),
        )
    if not step["video"]:
        return (
            "",
            (
                '<p class="flow-clip-note flow-no-clip">No recording of this'
                " step yet.</p>\n"
            ),
        )
    src = f'{media_base}/{step["video"]}'
    if step["is_gif"]:
        return (
            (
                f'<img src="{_esc(src)}" loading="lazy"'
                f' alt="Recording: {title}">\n'
            ),
            "",
        )
    start, end = step["clip_from"], step["clip_to"]
    attrs, fragment, note = "", "", "The whole recording of this step."
    if start is not None:
        attrs = f' data-from="{start:.2f}"'
        fragment = f"#t={start:.2f}"
        note = f"The recording starts at this step ({_clock(start)})."
        if end is not None:
            attrs += f' data-to="{end:.2f}"'
            fragment += f",{end:.2f}"
            note = (
                f"This step in the recording: {_clock(start)} to {_clock(end)}."
            )
    if step.get("poster"):
        attrs += f' poster="{_esc(step["poster"])}"'
    return (
        (
            f'<video class="flow-clip" controls preload="none"{attrs}'
            f' aria-label="Recording: {title}">\n'
            f'<source src="{_esc(src)}{fragment}" type="video/mp4">\n'
            "</video>\n"
            f'<p class="flow-clip-note">{note}</p>\n'
        ),
        "",
    )


@typechecked
def _step_html(
    *, step: dict[str, Any], media_base: str, extra: str = ""
) -> str:
    """One step card; *extra* goes at the bottom of the card."""
    kind = step["kind"]
    player, note = _media_html(step=step, media_base=media_base)
    with_media = " has-media" if player else ""
    if step.get("receipt"):
        with_media += " has-receipt"
    html = (
        f'<li class="flow-step kind-{kind}" id="step-{step["n"]}">\n'
        f'<div class="flow-step-num" aria-hidden="true">{step["n"]}</div>\n'
        f'<div class="flow-step-body{with_media}">\n'
        '<div class="flow-step-text">\n'
        f'<h2 class="flow-step-title">{_esc(step["title"])}</h2>'
        f'<span class="flow-kind">{_esc(KIND_CHIP[kind])}</span>'
        f'{_badge(status=step["story_status"])}\n'
        f'<p class="flow-step-what">{_esc(step["what"])}</p>\n'
    )
    if step.get("snippet"):
        html += _code_box(
            label=f'In the file {step["snippet_file"]}', code=step["snippet"]
        )
    if step.get("command"):
        html += _code_box(label="You type", code=step["command"])
    if step.get("story"):
        html += (
            '<p class="flow-step-more">'
            f'<a href="../stories/{_esc(step["story"])}.html">'
            f'This step in detail: {_esc(step["story_title"])} →</a></p>\n'
        )
    html += f"{note}</div>\n"
    if step.get("receipt"):
        # The receipt this step is about, between the text and the clip.
        html += (
            '<div class="flow-step-receipt">\n'
            f'<img src="../assets/receipts/{_esc(step["receipt"])}"'
            ' alt="The receipt of this step">\n'
            "</div>\n"
        )
    if player:
        html += f'<div class="flow-step-media">\n{player}</div>\n'
    return html + extra + "</div>\n</li>\n"


@typechecked
def flow_page_html(
    *,
    flow: dict[str, Any],
    flows: list[dict[str, Any]],
    head: str,
    nav: str,
    media_base: str,
) -> str:
    """The whole page of one flow.  *head* and *nav* (the top bar) come from
    generate_site (paths already those of a page in ``flows/``)."""
    position = flows.index(flow)
    main = (
        '<div class="main flow-page"'
        f' style="--flow:{_esc(flow["colour"])}">\n'
        '<div class="flow-head">\n'
        f'<p class="flow-kicker">Route {flow["n"]} of {len(flows)}</p>\n'
        f'<h1>{_esc(flow["title"])}</h1>\n'
        '<dl class="flow-facts">\n'
        f'<dt>For</dt><dd>{_esc(flow["who"])}</dd>\n'
        f'<dt>You end with</dt><dd>{_esc(flow["goal"])}</dd>\n'
        "</dl>\n</div>\n"
        '<div class="route-map">\n'
        f"{route_svg(flow=flow)}"
        "</div>\n"
        '<ol class="flow-steps">\n'
    )
    for step in flow["steps"]:
        # The little car, a joke at the bottom of one step: route_car.py.
        car = has_route_car(flow_id=flow["id"], step_n=step["n"])
        main += _step_html(
            step=step,
            media_base=media_base,
            extra=route_car_html() if car else "",
        )
    main += "</ol>\n"
    main += '<div class="nav-links">\n'
    for other, arrow in (
        (flows[position - 1] if position > 0 else None, "←"),
        (flows[position + 1] if position < len(flows) - 1 else None, "→"),
    ):
        if other is None:
            main += "<span></span>\n"
        elif arrow == "←":
            main += (
                f'<a href="{other["id"]}.html">← {_esc(other["title"])}</a>\n'
            )
        else:
            main += (
                f'<a href="{other["id"]}.html">{_esc(other["title"])} →</a>\n'
            )
    main += "</div>\n</div>\n"
    scripts = (
        '<script src="../assets/js/flows.js"></script>\n'
        '<script src="../assets/js/zoom-pane.js"></script>\n'
    )
    return head + nav + main + scripts + "</body>\n</html>\n"


@typechecked
def _poster_time(*, step: dict[str, Any]) -> float:
    """A moment inside the step's clip: the step is under way, not just
    typed."""
    start, end = step["clip_from"], step["clip_to"]
    if start is None:
        return 4.0
    if end is None:
        return start + 4.0
    return start + min((end - start) * 0.5, 6.0)


@typechecked
def write_posters(*, output_dir: Path, flows: list[dict[str, Any]]) -> int:
    """A still of every step's clip (``assets/posters/``), shown until the
    recording is played; taken from the recording itself, at a moment
    inside the step.  Only for recordings that are on this disk and when
    ffmpeg is installed; a step without a still keeps its plain player.
    Returns the number of stills."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return 0
    posters_dir = output_dir / "assets" / "posters"
    written = 0
    for flow in flows:
        for step in flow["steps"]:
            path = step.get("video_path")
            if not path or step["is_gif"] or not Path(path).is_file():
                continue
            posters_dir.mkdir(parents=True, exist_ok=True)
            name = f"{flow['id']}-{step['n']}.jpg"
            target = posters_dir / name
            for moment in (_poster_time(step=step), step["clip_from"] or 0.0):
                target.unlink(missing_ok=True)
                subprocess.run(  # nosec B603 - fixed arguments, our own files
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        "-y",
                        "-ss",
                        f"{moment:.2f}",
                        "-i",
                        path,
                        "-frames:v",
                        "1",
                        "-vf",
                        "scale=720:-2",
                        "-q:v",
                        "4",
                        str(target),
                    ],
                    check=False,
                    capture_output=True,
                )
                if target.is_file() and target.stat().st_size > 0:
                    step["poster"] = f"../assets/posters/{name}"
                    written += 1
                    break
    return written


@typechecked
def write_flow_pages(
    *,
    output_dir: Path,
    flows: list[dict[str, Any]],
    head_for: Callable[[str], str],
    nav_for: Callable[[str], str],
    media_base: str,
    posters: bool = False,
) -> int:
    """Write ``flows/<id>.html`` for every prepared flow and the page
    script; returns the number of pages.  With *posters*, each clip shows
    a still of itself until it is played (see ``write_posters``)."""
    if not flows:
        return 0
    flows_dir = output_dir / "flows"
    flows_dir.mkdir(parents=True, exist_ok=True)
    if posters:
        write_posters(output_dir=output_dir, flows=flows)
    for flow in flows:
        page = flow_page_html(
            flow=flow,
            flows=flows,
            head=head_for(flow["title"]),
            nav=nav_for(flow["id"]),
            media_base=media_base,
        )
        (flows_dir / f"{flow['id']}.html").write_text(page, encoding="utf-8")
    js_dir = output_dir / "assets" / "js"
    js_dir.mkdir(parents=True, exist_ok=True)
    (js_dir / "flows.js").write_text(flows_js(), encoding="utf-8")
    if any(has_route_car(flow_id=flow["id"]) for flow in flows):
        copy_route_car_art(output_dir=output_dir)
    return len(flows)


# ---------------------------------------------------------------------------
# Stylesheet and script
# ---------------------------------------------------------------------------
@typechecked
def flows_css() -> str:
    """Styles of the top bar, the route cards and the flow pages
    (appended to the site stylesheet; uses its colour variables)."""
    return (
        """
/* ---- The thin bar of routes on top of every page (flows.py) ---- */
.topbar {
  position: fixed; top: 0; left: 0; right: 0; z-index: 20;
  height: var(--topbar-height); display: flex; align-items: stretch;
  gap: 1.2rem; padding: 0 1rem; background: var(--bg-sidebar);
  border-bottom: 1px solid var(--border); white-space: nowrap;
  overflow-x: auto; scrollbar-width: none;
}
.topbar::-webkit-scrollbar { display: none; }
.topbar-home {
  display: flex; align-items: center; font-weight: 700; font-size: 0.9rem;
  color: var(--text);
}
.topbar-routes { display: flex; list-style: none; margin: 0; padding: 0; }
.topbar-routes li { display: flex; }
.topbar-routes a {
  display: flex; align-items: center; gap: 0.4rem; padding: 0 0.7rem;
  font-size: 0.82rem; color: var(--text-muted);
  border-bottom: 3px solid transparent; border-top: 3px solid transparent;
}
.topbar-routes a:hover { color: var(--text); text-decoration: none; }
.topbar-dot {
  width: 0.55rem; height: 0.55rem; border-radius: 50%;
  background: var(--flow); flex-shrink: 0;
}
.topbar-routes a.active {
  color: var(--text); font-weight: 600; background: var(--bg-card);
  border-bottom-color: var(--flow);
}
.topbar-routes a.related { border-bottom-color: var(--border); }

/* ---- Routes (flows.py) ---- */
.site-intro {
  max-width: 62rem; font-size: 1rem; line-height: 1.55;
  margin-bottom: 0.4rem;
}
.routes { margin: 0 0 1.2rem; }
.routes h2 { margin-top: 1rem; }
.routes-lead {
  color: var(--text-muted); font-size: 0.9rem; line-height: 1.5;
  max-width: 62rem; margin-bottom: 0.7rem;
}
.route-cards {
  display: grid; gap: 0.75rem;
  grid-template-columns: repeat(auto-fill, minmax(17rem, 1fr));
}
.route-card {
  display: flex; flex-direction: column; gap: 0.4rem;
  padding: 0.75rem 0.9rem; color: var(--text);
  background: var(--bg-card); border: 1px solid var(--border);
  border-left: 4px solid var(--flow); border-radius: 0 8px 8px 0;
  transition: box-shadow 0.15s, border-color 0.15s;
}
.route-card:hover {
  text-decoration: none; border-color: var(--flow);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.14);
}
.route-card-title { font-weight: 700; font-size: 1rem; }
.route-card-who {
  font-size: 0.82rem; line-height: 1.45; color: var(--text-muted); flex: 1;
}
.route-card-meta {
  display: flex; justify-content: space-between; gap: 0.5rem;
  font-size: 0.75rem; color: var(--text-muted);
}
.route-card:hover .route-card-meta span:last-child { color: var(--flow); }
.route-mini { width: 100%; height: 22px; display: block; }
.route-line {
  fill: none; stroke: var(--flow); stroke-width: 3;
  stroke-linejoin: round; stroke-linecap: round;
}
.route-mini .route-line { stroke-width: 2; opacity: 0.55; }
.mini-stop { fill: var(--bg-card); stroke: var(--flow); stroke-width: 2; }
.mini-stop.kind-program { fill: var(--flow); }
.mini-stop.kind-outside { stroke-dasharray: 2 2; }
.story-routes {
  font-size: 0.8rem; color: var(--text-muted); margin-top: 0.45rem;
}

/* The page of one route */
.flow-page { max-width: 80rem; }
.flow-head {
  border-left: 4px solid var(--flow); background: var(--bg-card);
  border-radius: 0 8px 8px 0; padding: 0.8rem 1rem; margin-bottom: 1rem;
}
.flow-kicker {
  font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--text-muted); margin-bottom: 0.15rem;
}
.flow-facts {
  display: grid; grid-template-columns: max-content 1fr;
  gap: 0.3rem 0.9rem; font-size: 0.92rem; line-height: 1.45;
}
.flow-facts dt { font-weight: 700; color: var(--text-muted); }
.route-map {
  overflow-x: auto; background: var(--bg-card);
  border: 1px solid var(--border); border-radius: 8px;
  padding: 0.5rem 0.6rem; margin-bottom: 1.4rem;
}
.route-svg { display: block; width: 100%; min-width: 50rem; height: auto; }
.route-lane { fill: var(--bg); }
.route-lane-label {
  fill: var(--text-muted); font-size: 12px; font-weight: 600;
}
.route-guide { stroke: var(--border); stroke-width: 1; stroke-dasharray: 2 3; }
.route-stop circle {
  fill: var(--bg-card); stroke: var(--flow); stroke-width: 2.5;
}
.route-stop.kind-program circle { fill: var(--flow); }
.route-stop.kind-outside circle { stroke-dasharray: 4 3; }
.route-num {
  font-size: 12px; font-weight: 700; fill: var(--text);
  text-anchor: middle; dominant-baseline: central;
}
.route-stop.kind-program .route-num { fill: #fff; }
.route-stop-title { font-size: 11.5px; fill: var(--text); text-anchor: middle; }
.route-stop:hover .route-stop-title { fill: var(--flow); font-weight: 600; }
.route-stop:hover circle { stroke-width: 4; }

.flow-steps { list-style: none; }
.flow-step {
  display: grid; grid-template-columns: 2.5rem minmax(0, 1fr);
  gap: 0 0.9rem; position: relative; padding-bottom: 1.1rem;
  scroll-margin-top: 0.75rem;
}
.flow-step::before {
  content: ""; position: absolute; left: calc(1.25rem - 1px);
  top: 2.5rem; bottom: 0; width: 2px; background: var(--flow); opacity: 0.4;
}
.flow-step:last-child::before { display: none; }
.flow-step-num {
  width: 2.5rem; height: 2.5rem; border-radius: 50%;
  border: 2.5px solid var(--flow); background: var(--bg-card);
  display: flex; align-items: center; justify-content: center;
  font-weight: 700; position: relative; z-index: 1;
}
.flow-step.kind-program .flow-step-num { background: var(--flow); color: #fff; }
.flow-step.kind-outside .flow-step-num { border-style: dashed; }
.flow-step-body {
  background: var(--bg-card); border: 1px solid var(--border);
  border-radius: 8px; padding: 0.75rem 0.95rem;
}
.flow-step-body.has-media {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 27rem);
  gap: 0.8rem 1.2rem; align-items: start;
}
.flow-step:target .flow-step-body {
  border-color: var(--flow); box-shadow: 0 0 0 2px var(--flow);
}
.main .flow-step-title {
  display: inline; font-size: 1.05rem; margin: 0; color: var(--text);
}
.flow-kind {
  display: inline-block; font-size: 0.66rem; text-transform: uppercase;
  letter-spacing: 0.05em; color: var(--text-muted); white-space: nowrap;
  border: 1px solid var(--border); border-radius: 10px;
  padding: 0.05rem 0.5rem; margin-left: 0.6rem; vertical-align: 0.12rem;
}
.flow-step.kind-outside .flow-kind { border-style: dashed; }
.flow-step-what {
  font-size: 0.93rem; line-height: 1.5; margin-top: 0.4rem; max-width: 44rem;
}
.flow-code { margin-top: 0.6rem; }
.flow-code-label { font-size: 0.72rem; color: var(--text-muted); }
.flow-code pre {
  margin-top: 0.15rem; padding: 0.5rem 0.7rem; border-radius: 6px;
  background: #1a1b26; color: #c0caf5; font-size: 0.8rem; line-height: 1.45;
  white-space: pre-wrap; overflow-wrap: anywhere;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.flow-code { max-width: 46rem; }
.flow-step-more { font-size: 0.84rem; margin-top: 0.6rem; }
.flow-step-media video, .flow-step-media img {
  display: block; width: 100%; aspect-ratio: 4 / 3; object-fit: contain;
  background: #1a1b26; border: 1px solid var(--border); border-radius: 8px;
}
.flow-clip-note {
  font-size: 0.75rem; color: var(--text-muted); margin-top: 0.3rem;
}
.flow-no-clip { font-style: italic; }
/* The receipt a step is about stands between its text and its clip; the
   text column gets narrower and wraps more. */
.flow-step-body.has-receipt {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 12.5rem);
  gap: 0.8rem 1.2rem; align-items: start;
}
.flow-step-body.has-media.has-receipt {
  grid-template-columns: minmax(12rem, 1fr) minmax(0, 12.5rem) minmax(0, 27rem);
}
.flow-step-receipt img {
  display: block; width: 100%; height: auto; background: #fff;
  border: 1px solid var(--border); border-radius: 4px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.12);
}
@media (max-width: 1100px) {
  .flow-step-body.has-media, .flow-step-body.has-receipt,
  .flow-step-body.has-media.has-receipt {
    grid-template-columns: minmax(0, 1fr);
  }
  .flow-step-media { max-width: 34rem; }
  .flow-step-receipt { max-width: 14rem; }
}
"""
        + route_car_css()
    )


@typechecked
def flows_js() -> str:
    """Script of a flow page: a clip plays its own step only (from
    ``data-from`` to ``data-to``), and one recording plays at a time."""
    return r"""
(function() {
  'use strict';
  var clips = document.querySelectorAll('video.flow-clip');
  clips.forEach(function(video) {
    var from = parseFloat(video.getAttribute('data-from')) || 0;
    var to = parseFloat(video.getAttribute('data-to')) || 0;
    var started = false;
    var free = false;  // the viewer moved outside the clip: play on freely
    var ours = false;  // the seek in progress is ours, not the viewer's
    function toStart() {
      ours = true;
      try { video.currentTime = from; } catch (e) { ours = false; }
    }
    video.addEventListener('seeked', function() {
      if (ours) { ours = false; return; }
      var t = video.currentTime;
      if (t < from - 0.5 || (to && t > to + 0.5)) free = true;
    });
    video.addEventListener('loadedmetadata', function() {
      if (from > 0 && video.currentTime < from) toStart();
    });
    video.addEventListener('play', function() {
      clips.forEach(function(other) {
        if (other !== video) other.pause();
      });
      if (!started) {
        started = true;
        if (from > 0 && video.currentTime < from) toStart();
      } else if (!free && to && video.currentTime >= to - 0.05) {
        toStart();
      }
    });
    video.addEventListener('timeupdate', function() {
      if (!free && to && !video.paused && video.currentTime >= to) {
        video.pause();
      }
    });
  });
})();
"""
