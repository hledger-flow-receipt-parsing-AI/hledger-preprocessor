"""Turn scenes into one self-contained, looping animated SVG.

All motion is CSS keyframes on a single shared timeline of ``total``
seconds, so the file animates on its own (also as an ``<img>``), and a page
can still steer it: every animation has the same duration and start, so
setting their ``currentTime`` (Web Animations API) jumps the whole cartoon
to one moment.  ``data-scenes`` on the root lists each scene's start, end
and the DAG layers it shows, for pages that follow their demo video.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from typeguard import typechecked

from .style import INK, PAPER, backdrop, c, text

WIDTH = 480
HEIGHT = 300
STAGE_H = 232  # drawing area; the caption band is below it
FADE = 0.3

Keys = List[Tuple[float, Dict[str, float]]]
DEFAULTS = {
    "x": 0.0,
    "y": 0.0,
    "r": 0.0,
    "s": 1.0,
    "sx": 1.0,
    "sy": 1.0,
    "o": 1.0,
}


@typechecked
@dataclass
class Move:
    """An animated wrapper; keys are scene-local seconds -> properties
    (x, y translate px; r rotate deg; s/sx/sy scale; o opacity)."""

    cls: str
    keys: Keys
    origin: str = "50% 50%"


@typechecked
@dataclass
class Scene:
    """One step of the cartoon."""

    id: str
    caption: str
    layers: tuple[str, ...]
    focus: bool = False
    duration: float = 3.0
    # The length the scene's keys were written for; motion is scaled to
    # ``duration`` so a shorter scene plays the same moves faster.
    design: float = 3.0
    blob: str = "butter"
    lines: str = "salmon"
    parts: list[str] = field(default_factory=list)
    moves: list[Move] = field(default_factory=list)


@typechecked
class Stage:
    """Collects a scene's drawing; ``put`` places a static fragment and
    ``move`` an animated one."""

    def __init__(self, *, uid: str, scene: Scene) -> None:
        self.uid = uid
        self.scene = scene

    def put(
        self, *, svg: str, x: float = 0, y: float = 0, s: float = 1
    ) -> None:
        tf = f"translate({x:.1f},{y:.1f})" + (
            f" scale({s:.3f})" if s != 1 else ""
        )
        self.scene.parts.append(f'<g transform="{tf}">{svg}</g>')

    def move(
        self,
        *,
        svg: str,
        keys: Keys,
        x: float = 0,
        y: float = 0,
        s: float = 1,
        origin: str = "50% 50%",
    ) -> None:
        cls = f"{self.uid}-{self.scene.id}-m{len(self.scene.moves)}"
        # Scale inside the animated group, so keys are stage pixels.
        inner = f'<g transform="scale({s:.3f})">{svg}</g>' if s != 1 else svg
        self.scene.parts.append(
            f'<g transform="translate({x:.1f},{y:.1f})">'
            f'<g class="{cls}">{inner}</g></g>'
        )
        self.scene.moves.append(Move(cls=cls, keys=keys, origin=origin))


@typechecked
def _state(*, keys: Keys) -> list[tuple[float, dict[str, float]]]:
    """Carry unspecified properties forward from the previous key."""
    current = dict(DEFAULTS)
    out = []
    for t, props in sorted(keys, key=lambda k: k[0]):
        current = {**current, **props}
        out.append((t, dict(current)))
    return out


@typechecked
def _css_props(*, p: dict[str, float]) -> str:
    sx = p["s"] * p["sx"]
    sy = p["s"] * p["sy"]
    return (
        f"transform:translate({p['x']:.2f}px,{p['y']:.2f}px)"
        f" rotate({p['r']:.2f}deg) scale({sx:.3f},{sy:.3f});"
        f"opacity:{p['o']:.3f}"
    )


@typechecked
def _pct(*, t: float, total: float) -> str:
    return f"{max(0.0, min(100.0, 100 * t / total)):.3f}%"


@typechecked
def _move_keyframes(
    *, move: Move, start: float, total: float, speed: float = 1.0
) -> str:
    states = _state(keys=move.keys)
    frames = [(0.0, states[0][1])]
    frames += [(start + t * speed, p) for t, p in states]
    frames.append((total, states[-1][1]))
    body = "".join(
        f"{_pct(t=t, total=total)}{{{_css_props(p=p)};"
        "animation-timing-function:ease-in-out}"
        for t, p in frames
    )
    return f"@keyframes {move.cls}{{{body}}}"


@typechecked
def _scene_keyframes(
    *, name: str, start: float, end: float, total: float
) -> str:
    pts = [
        (0.0, 0),
        (start, 0),
        (start + FADE, 1),
        (end - FADE, 1),
        (end, 0),
        (total, 0),
    ]
    body = "".join(f"{_pct(t=t, total=total)}{{opacity:{o}}}" for t, o in pts)
    return f"@keyframes {name}{{{body}}}"


@typechecked
def wrap_caption(*, s: str, width: int = 58) -> list[str]:
    """Break a caption into lines of at most *width* characters."""
    words, lines, cur = s.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


@typechecked
def render(*, uid: str, title: str, scenes: list[Scene], defs: str = "") -> str:
    """The animated SVG for one story."""
    total = round(sum(sc.duration for sc in scenes), 3)
    css: list[str] = [
        (
            f".{uid} text{{font-family:'Trebuchet MS','Segoe"
            " UI',system-ui,sans-serif}"
        ),
    ]
    groups: list[str] = []
    meta = []
    t = 0.0
    # The still frame for reduced motion: the middle of the first focus scene.
    key_time = scenes[0].duration * 0.6
    focus_found = False
    for i, sc in enumerate(scenes):
        start, end = t, t + sc.duration
        if sc.focus and not focus_found:
            key_time, focus_found = start + sc.duration * 0.6, True
        name = f"{uid}-s{i}"
        css.append(
            _scene_keyframes(name=name, start=start, end=end, total=total)
        )
        css.append(
            f".{name}{{opacity:0;animation:{name} {total}s linear infinite}}"
        )
        speed = sc.duration / (sc.design or sc.duration)
        for mv in sc.moves:
            css.append(
                _move_keyframes(move=mv, start=start, total=total, speed=speed)
            )
            css.append(
                f".{mv.cls}{{transform-box:fill-box;"
                f"transform-origin:{mv.origin};"
                f"animation:{mv.cls} {total}s infinite}}"
            )
        lines = wrap_caption(s=sc.caption)
        cap_y = STAGE_H + (34 if len(lines) == 1 else 26)
        caption = "".join(
            text(x=WIDTH / 2, y=cap_y + k * 19, s=ln, size=15, weight=600)
            for k, ln in enumerate(lines[:2])
        )
        dot_x = WIDTH / 2 - (len(scenes) - 1) * 7 + i * 14
        badge = ""
        if sc.focus:
            badge = (
                '<rect x="12" y="12" width="84" height="22" rx="11"'
                f' fill="{c(name="sun")}" stroke="{INK}" stroke-width="2"/>'
                + text(x=54, y=27.5, s="this story", size=12)
            )
        groups.append(
            f'<g class="{name}">'
            + backdrop(
                uid=f"{uid}-clip{i}",
                cx=WIDTH / 2,
                cy=STAGE_H / 2 + 6,
                rx=WIDTH / 2 - 26,
                ry=STAGE_H / 2 - 14,
                fill=sc.blob,
                lines=sc.lines,
                seed=i * 13 + 5,
            )
            + f'<g class="{uid}-ink">{"".join(sc.parts)}</g>'
            + badge
            + caption
            + f'<circle cx="{dot_x:.1f}" cy="{STAGE_H + 6}" r="4.5"'
            f' fill="{INK}"/>'
            + "</g>"
        )
        meta.append(
            {
                "id": sc.id,
                "start": round(start, 3),
                "end": round(end, 3),
                "layers": list(sc.layers),
                "focus": sc.focus,
            }
        )
        t = end
    dots = "".join(
        f'<circle cx="{WIDTH / 2 - (len(scenes) - 1) * 7 + i * 14:.1f}"'
        f' cy="{STAGE_H + 6}" r="3.5" fill="none" stroke="{INK}"'
        ' stroke-width="1.6"/>'
        for i in range(len(scenes))
    )
    css.append(
        "@media (prefers-reduced-motion: reduce){"
        f".{uid} [class^='{uid}-']{{animation-play-state:paused!important;"
        f"animation-delay:-{key_time:.2f}s!important}}}}"
    )
    from html import escape

    captions = " ".join(f"{i + 1}. {sc.caption}" for i, sc in enumerate(scenes))
    return (
        f'<svg class="story-anim {uid}" xmlns="http://www.w3.org/2000/svg"'
        f' viewBox="0 0 {WIDTH} {HEIGHT}" role="img"'
        f' aria-labelledby="{uid}-t {uid}-d"'
        f" data-duration=\"{total}\" data-scenes='{escape(json.dumps(meta))}'>"
        f'<title id="{uid}-t">{escape(title)}</title>'
        f'<desc id="{uid}-d">{escape(captions)}</desc>'
        f"<defs>{defs}</defs>"
        f"<style>{''.join(css)}</style>"
        f'<rect width="{WIDTH}" height="{HEIGHT}" rx="14" fill="{PAPER}"/>'
        + "".join(groups)
        + dots
        + "</svg>"
    )
