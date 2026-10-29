"""Doodle style after selfprivacy.org: dark indigo ink with small gaps in the
strokes, round caps, flat pastel (Nord-like) fills, and soft blob
backgrounds with contour lines."""

from __future__ import annotations

import math
import random
from typing import Sequence, Tuple

from typeguard import typechecked

INK = "#2b1d4c"
PAPER = "#fffdf7"
COLOURS: dict[str, str] = {
    "sage": "#b9cda6",
    "green": "#a3be8c",
    "salmon": "#e0ac9c",
    "clay": "#d08770",
    "butter": "#ffe8a2",
    "sun": "#ffd84d",
    "teal": "#8fbcbb",
    "sky": "#88c0d0",
    "ice": "#d8ebf0",
    "steel": "#5e81ac",
    "skin": "#f5cdcd",
    "cheek": "#eaa0a0",
    "mauve": "#b48ead",
    "plum": "#a971a1",
    "hair": "#e6e1ee",
    "amber": "#c8874b",
    "white": "#ffffff",
    "cream": "#fbf3e4",
}
STROKE = 3.0

Point = Tuple[float, float]


@typechecked
def c(*, name: str) -> str:
    """Palette colour by name (hex passes through)."""
    return name if name.startswith("#") else COLOURS[name]


@typechecked
def gaps(*, seed: int) -> str:
    """Attributes that break a stroke in two or three places, the way the
    selfprivacy drawings leave little gaps in their outlines."""
    rng = random.Random(seed)
    a = rng.uniform(28, 46)
    g1 = rng.uniform(2.0, 4.0)
    b = rng.uniform(18, 34)
    g2 = rng.uniform(1.5, 3.0)
    rest = max(100 - a - g1 - b - g2, 1)
    off = rng.uniform(0, 100)
    return (
        f'pathLength="100" stroke-dasharray="{a:.1f} {g1:.1f} {b:.1f} '
        f'{g2:.1f} {rest:.1f} 0" stroke-dashoffset="{off:.1f}"'
    )


@typechecked
def _ink(*, fill: str, seed: int | None, width: float) -> str:
    dash = f" {gaps(seed=seed)}" if seed is not None else ""
    return (
        f'fill="{c(name=fill) if fill != "none" else "none"}" stroke="{INK}"'
        f' stroke-width="{width}" stroke-linecap="round"'
        f' stroke-linejoin="round"{dash}'
    )


@typechecked
def path(
    *, d: str, fill: str = "none", seed: int | None = 0, width: float = STROKE
) -> str:
    return f'<path d="{d}" {_ink(fill=fill, seed=seed, width=width)}/>'


@typechecked
def rect(
    *,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float = 4,
    fill: str = "white",
    seed: int | None = 0,
    width: float = STROKE,
) -> str:
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"'
        f' rx="{r:.1f}" {_ink(fill=fill, seed=seed, width=width)}/>'
    )


@typechecked
def circle(
    *,
    cx: float,
    cy: float,
    r: float,
    fill: str = "white",
    seed: int | None = 0,
    width: float = STROKE,
) -> str:
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"'
        f" {_ink(fill=fill, seed=seed, width=width)}/>"
    )


@typechecked
def ellipse(
    *,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    fill: str = "white",
    seed: int | None = 0,
    width: float = STROKE,
) -> str:
    return (
        f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}"'
        f" {_ink(fill=fill, seed=seed, width=width)}/>"
    )


@typechecked
def dot(*, cx: float, cy: float, r: float = 2.2, fill: str = INK) -> str:
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"'
        f' fill="{c(name=fill) if not fill.startswith("#") else fill}"/>'
    )


@typechecked
def line(
    *,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    colour: str = INK,
    width: float = STROKE,
) -> str:
    col = colour if colour.startswith("#") else c(name=colour)
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"'
        f' stroke="{col}" stroke-width="{width}" stroke-linecap="round"/>'
    )


@typechecked
def hatch(
    *,
    x: float,
    y: float,
    n: int = 3,
    step: float = 5,
    length: float = 7,
    angle: float = 60,
    colour: str = INK,
    width: float = 2.0,
) -> str:
    """A few short parallel strokes: the shading marks of the drawings."""
    dx = math.cos(math.radians(angle)) * length
    dy = math.sin(math.radians(angle)) * length
    return "".join(
        line(
            x1=x + i * step,
            y1=y,
            x2=x + i * step + dx,
            y2=y + dy,
            colour=colour,
            width=width,
        )
        for i in range(n)
    )


@typechecked
def text(
    *,
    x: float,
    y: float,
    s: str,
    size: float = 12,
    weight: int = 700,
    fill: str = INK,
    anchor: str = "middle",
) -> str:
    from html import escape

    col = fill if fill.startswith("#") else c(name=fill)
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}"'
        f' font-weight="{weight}" fill="{col}" text-anchor="{anchor}"'
        " font-family=\"'Trebuchet MS', 'Segoe UI', system-ui, sans-serif\">"
        f"{escape(s)}</text>"
    )


@typechecked
def _smooth_closed(*, pts: Sequence[Point]) -> str:
    """Closed Catmull-Rom spline through *pts* as a cubic Bezier path."""
    n = len(pts)
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(n):
        p0, p1 = pts[(i - 1) % n], pts[i]
        p2, p3 = pts[(i + 1) % n], pts[(i + 2) % n]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += (
            f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f}"
            f" {p2[0]:.1f},{p2[1]:.1f}"
        )
    return d + "Z"


@typechecked
def blob_path(
    *,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    seed: int,
    wobble: float = 0.13,
) -> str:
    rng = random.Random(seed)
    pts: list[Point] = []
    for k in range(9):
        a = 2 * math.pi * k / 9 + rng.uniform(-0.15, 0.15)
        f = 1 + rng.uniform(-wobble, wobble)
        pts.append((cx + math.cos(a) * rx * f, cy + math.sin(a) * ry * f))
    return _smooth_closed(pts=pts)


@typechecked
def backdrop(
    *,
    uid: str,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    fill: str,
    lines: str,
    seed: int,
) -> str:
    """Soft organic blob with topographic contour squiggles, no outline."""
    d = blob_path(cx=cx, cy=cy, rx=rx, ry=ry, seed=seed)
    rng = random.Random(seed + 7)
    squiggles = []
    for k in range(7):
        y0 = cy - ry + (k + 0.6) * (2 * ry / 7)
        amp = rng.uniform(5, 11)
        ph = rng.uniform(0, 6.28)
        pts = " ".join(
            f"{cx - rx + i * (2 * rx / 16):.1f},"
            f"{y0 + amp * math.sin(ph + i * 0.7):.1f}"
            for i in range(17)
        )
        dash = "" if k % 2 else ' stroke-dasharray="14 6 3 6"'
        squiggles.append(
            f'<polyline points="{pts}" fill="none" stroke="{c(name=lines)}"'
            f' stroke-width="2" stroke-linecap="round"{dash}/>'
        )
    return (
        f'<clipPath id="{uid}"><path d="{d}"/></clipPath>'
        f'<path d="{d}" fill="{c(name=fill)}"/>'
        f'<g clip-path="url(#{uid})" opacity="0.55">{"".join(squiggles)}</g>'
    )
