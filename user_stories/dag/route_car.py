"""The little car in the last step of the route "Starting from nothing".

A joke for whoever reads that route to its end (the route goes from nothing
to something, like Drake's song "Started from the bottom"): at the bottom of
the last step a white stretch convertible drives out of its box to the
right and comes back to the left, again and again.  50 Cent is at the
wheel, a puppet of our own stares from the back seat, the wheels are
Drake's head and Drake crip-walks just behind the car.

The pictures of the two men are cut from pictures the site's owner chose
(``route_car/``, copied into ``assets/route_car/`` of the site); the car, the
puppets and Drake's body are drawn here as SVG.  The motion is CSS only and
stops for a reader who asked for less motion.

Another picture on the back seat: put the file under ``route_car/`` and
set ``BACK_SEAT_IMAGE`` to its path relative to that folder (for example
``"back-seat.png"`` or ``"riders/back-seat.gif"``), then rebuild the site.
It is published as ``assets/route_car/back-seat<suffix>`` and stands on the
rider's shoulders, its bottom edge on the seat; a cut-out head with a
transparent background looks best.  ``None`` keeps the drawn puppet; a path
that is not a picture file gives a warning and keeps the puppet too.  The
back-seat rider sits still unless ``BACK_SEAT_WOBBLE`` is True.

The licence plate on the side reads ``PLATE_TEXT``; it is turned back
whenever the car drives to the left, so it never reads mirrored.

``flows.py`` puts it at the bottom of the step ``ROUTE_CAR_STEPS`` names
and appends ``route_car_css`` to its stylesheet.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from typeguard import typechecked

ART_DIR = Path(__file__).parent / "route_car"
ART_FILES = ("drake-head.png", "drake-wheel.png", "fifty-head.png")
# The site path of the pictures, seen from a page in flows/.
ART_BASE = "../assets/route_car"
# Route id -> the number of the step that ends with the car.
ROUTE_CAR_STEPS = {"start-from-nothing": 12}

# The picture on the back seat, relative to ART_DIR; None draws the puppet.
BACK_SEAT_IMAGE: str | None = "back_seat.png"
BACK_SEAT_NAME = "back-seat"
# Whether the back-seat rider nods along (the driver always does).
BACK_SEAT_WOBBLE: bool = False
# The licence plate on the side of the car.
PLATE_TEXT = "NOW WE HERE"
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")

# Where the riders sit (x of the middle of their seat), front to back; the
# third seat stays empty.
_DRIVER_X, _PUPPET_X, _EMPTY_SEAT_X = 214, 152, 92
# The two wheels: centre x; both stand on the road at y 108.
_WHEEL_XS = (62, 274)
_WHEEL_Y, _WHEEL_R = 90, 18


@typechecked
def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@typechecked
def has_route_car(*, flow_id: str, step_n: int | None = None) -> bool:
    """Whether the page of *flow_id* has the car (in its step *step_n*,
    when given)."""
    if flow_id not in ROUTE_CAR_STEPS:
        return False
    return step_n is None or ROUTE_CAR_STEPS[flow_id] == step_n


@typechecked
def back_seat_file(
    *, image: str | None, warn: Callable[[str], None] = print
) -> Path | None:
    """The picture file *image* names (a path relative to ``ART_DIR``), or
    None for the drawn puppet; a path that is not a picture file warns."""
    if not image or not image.strip():
        return None
    path = ART_DIR / image.strip()
    if not path.is_file():
        warn(f"  warning: no back-seat picture {path}; drawing the puppet")
        return None
    if path.suffix.lower() not in PICTURE_SUFFIXES:
        warn(
            f"  warning: back-seat picture {path} is not one of"
            f" {', '.join(PICTURE_SUFFIXES)}; drawing the puppet"
        )
        return None
    return path


@typechecked
def back_seat_site_name(*, path: Path) -> str:
    """The name the back-seat picture has in ``assets/route_car/``."""
    return BACK_SEAT_NAME + path.suffix.lower()


@typechecked
def copy_route_car_art(
    *,
    output_dir: Path,
    back_seat: str | None = BACK_SEAT_IMAGE,
    warn: Callable[[str], None] = print,
) -> int:
    """Copy the pictures (and the back-seat picture, when one is set) into
    ``assets/route_car/`` of the site; returns how many were copied."""
    target = output_dir / "assets" / "route_car"
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name in ART_FILES:
        source = ART_DIR / name
        if source.is_file():
            shutil.copy2(source, target / name)
            copied += 1
    picture = back_seat_file(image=back_seat, warn=warn)
    if picture is not None:
        shutil.copy2(picture, target / back_seat_site_name(path=picture))
        copied += 1
    return copied


@typechecked
def _seat(*, x: int) -> str:
    return (
        f'<rect class="rc-seat" x="{x - 17}" y="35" width="34" height="27"'
        ' rx="7"/>'
    )


@typechecked
def _bigger(*, x: int, svg: str) -> str:
    """A rider a third larger than the car would allow, so the faces still
    read when the car is small; grown from the middle of the seat."""
    return (
        f'<g transform="translate({x} 64) scale(1.3) translate({-x} -64)">'
        f"{svg}</g>"
    )


@typechecked
def _driver(*, art_base: str) -> str:
    x = _DRIVER_X
    return (
        '<g class="rc-rider rc-rider-1">'
        f'<rect x="{x - 15}" y="46" width="30" height="18" rx="8"'
        ' fill="#17171b"/>'
        f'<image href="{art_base}/fifty-head.png" x="{x - 16}" y="15"'
        ' width="32" height="35"/>'
        "</g>"
    )


@typechecked
def _rider_classes(*, wobble: bool, kind: str) -> str:
    still = "" if wobble else " rc-still"
    return f"rc-rider rc-rider-2 {kind}{still}"


@typechecked
def _back_seat_picture(*, href: str, wobble: bool) -> str:
    """The back-seat rider as a picture standing on dark shoulders."""
    x = _PUPPET_X
    classes = _rider_classes(wobble=wobble, kind="rc-back-seat-picture")
    return (
        f'<g class="{classes}">'
        f'<rect x="{x - 15}" y="46" width="30" height="18" rx="8"'
        ' fill="#3b3f46"/>'
        f'<image href="{href}" x="{x - 17}" y="12" width="34" height="40"'
        ' preserveAspectRatio="xMidYMax meet"/>'
        "</g>"
    )


@typechecked
def _puppet(*, wobble: bool) -> str:
    """A lavender puppet with a knitted hat and a hard stare (our own)."""
    x = _PUPPET_X
    classes = _rider_classes(wobble=wobble, kind="rc-puppet")
    return (
        f'<g class="{classes}">'
        f'<rect x="{x - 15}" y="46" width="30" height="18" rx="8"'
        ' fill="#2a9d8f"/>'
        f'<rect x="{x - 13}" y="18" width="26" height="30" rx="11"'
        ' fill="#b197fc" stroke="#7048e8" stroke-width="1"/>'
        f'<path d="M{x - 13} 27 Q{x} 7 {x + 13} 27 Z" fill="#ff6b6b"/>'
        f'<rect x="{x - 14}" y="25" width="28" height="4" rx="2"'
        ' fill="#e03131"/>'
        f'<circle cx="{x}" cy="14" r="3" fill="#fff"/>'
        # Wide eyes, small pupils turned to the reader, brows pulled down.
        f'<circle cx="{x - 5.5}" cy="35" r="4.4" fill="#fff" stroke="#333"'
        ' stroke-width=".6"/>'
        f'<circle cx="{x + 5.5}" cy="35" r="4.4" fill="#fff" stroke="#333"'
        ' stroke-width=".6"/>'
        f'<circle cx="{x - 4.6}" cy="36.2" r="1.3" fill="#111"/>'
        f'<circle cx="{x + 6.4}" cy="36.2" r="1.3" fill="#111"/>'
        f'<path d="M{x - 10.5} 29 L{x - 1.5} 32" stroke="#3b2a5a"'
        ' stroke-width="2.4" stroke-linecap="round"/>'
        f'<path d="M{x + 10.5} 29 L{x + 1.5} 32" stroke="#3b2a5a"'
        ' stroke-width="2.4" stroke-linecap="round"/>'
        f'<path d="M{x - 5} 44 Q{x} 42.6 {x + 5} 44" fill="none"'
        ' stroke="#5c1a33" stroke-width="1.8" stroke-linecap="round"/>'
        "</g>"
    )


@typechecked
def _wheel(*, x: int, art_base: str) -> str:
    r, y = _WHEEL_R, _WHEEL_Y
    inner = r - 3.5
    return (
        '<g class="rc-wheel">'
        f'<circle cx="{x}" cy="{y}" r="{r}" fill="#1f2024"/>'
        f'<image href="{art_base}/drake-wheel.png" x="{x - inner}"'
        f' y="{y - inner}" width="{inner * 2}" height="{inner * 2}"/>'
        f'<circle cx="{x}" cy="{y}" r="{inner}" fill="none"'
        ' stroke="#c9ced6" stroke-width="1.2"/>'
        "</g>"
    )


@typechecked
def car_svg(
    *,
    art_base: str = ART_BASE,
    back_seat: str | None = BACK_SEAT_IMAGE,
    back_seat_wobble: bool = BACK_SEAT_WOBBLE,
    plate: str = PLATE_TEXT,
    warn: Callable[[str], None] = print,
) -> str:
    """The white stretch convertible, facing right, standing on y 108;
    *back_seat*, *back_seat_wobble* and *plate* as in ``BACK_SEAT_IMAGE``,
    ``BACK_SEAT_WOBBLE`` and ``PLATE_TEXT``."""
    picture = back_seat_file(image=back_seat, warn=warn)
    rider = (
        _puppet(wobble=back_seat_wobble)
        if picture is None
        else _back_seat_picture(
            href=f"{art_base}/{back_seat_site_name(path=picture)}",
            wobble=back_seat_wobble,
        )
    )
    # The body: beltline at y 57, sill at y 90, an arch over each wheel.
    body = (
        "M22 57 L250 57 Q300 58 326 64 Q336 67 336 76 L336 82"
        " Q336 90 328 90 L296 90 A22 22 0 0 0 252 90 L84 90"
        " A22 22 0 0 0 40 90 L16 90 Q8 90 8 82 L8 68 Q8 57 22 57 Z"
    )
    doors = "".join(
        f'<line class="rc-line" x1="{x}" y1="60" x2="{x}" y2="88"/>'
        f'<rect class="rc-chrome" x="{x - 15}" y="63" width="9" height="2.6"'
        ' rx="1.3"/>'
        for x in (124, 240)
    )
    strip = "".join(
        f'<line class="rc-strip" x1="{a}" y1="74" x2="{b}" y2="74"/>'
        for a, b in ((12, 46), (78, 258), (290, 334))
    )
    # A plate big enough to read on the small car, between the doors.
    plate_svg = (
        '<rect class="rc-plate" x="128" y="63" width="108" height="22"'
        ' rx="3"/>'
        '<text class="rc-plate-text" x="182" y="74.6" text-anchor="middle"'
        ' dominant-baseline="central" textLength="98"'
        f' lengthAdjust="spacingAndGlyphs">{_esc(plate)}</text>'
    )
    return (
        '<svg class="rc-car" viewBox="0 0 340 112" aria-hidden="true">'
        "<defs>"
        '<linearGradient id="rc-paint" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#ffffff"/>'
        '<stop offset="1" stop-color="#d9dee6"/>'
        "</linearGradient>"
        "</defs>"
        '<ellipse class="rc-shadow" cx="172" cy="108" rx="160" ry="3.5"/>'
        '<g class="rc-body">'
        + _seat(x=_EMPTY_SEAT_X)
        + _seat(x=_PUPPET_X)
        + _seat(x=_DRIVER_X)
        + _bigger(x=_PUPPET_X, svg=rider)
        + _bigger(x=_DRIVER_X, svg=_driver(art_base=art_base))
        # The folded roof on the back, the windshield in front.
        + '<rect x="22" y="49" width="42" height="10" rx="5" fill="#d8d2c4"'
        ' stroke="#a99f8b" stroke-width="1"/>'
        '<path class="rc-glass" d="M253 57 L238 29 L232 30 L246 57 Z"/>'
        f'<path class="rc-paint" d="{body}"/>'
        + strip
        + doors
        + plate_svg
        + '<ellipse cx="244" cy="55" rx="5.5" ry="3" class="rc-paint"/>'
        '<ellipse cx="329" cy="69" rx="5" ry="3" fill="#fff3bf"'
        ' stroke="#c9b458" stroke-width="1"/>'
        '<rect x="8.5" y="62" width="5" height="8" rx="1.5" fill="#e5484d"/>'
        '<rect x="331" y="80" width="6" height="4" rx="2" class="rc-chrome"/>'
        "</g>"
        + "".join(_wheel(x=x, art_base=art_base) for x in _WHEEL_XS)
        + "</svg>"
    )


@typechecked
def dancer_svg(*, art_base: str = ART_BASE) -> str:
    """Drake in white, seen from the front with his head in profile,
    crip-walking; feet on y 108 like the car.  Each shoe points outwards
    and swivels on its heel (``scaleX`` from 1 to -1 turns the toes in)."""

    def leg(*, x: int, side: str, toe: int) -> str:
        # toe: -1 points the shoe left, 1 right (outwards when standing).
        heel = x + 4
        shoe = (
            f"M{heel - 3 * toe} 102 h{13 * toe} q{5 * toe} 0 {5 * toe} 4"
            f" v2.5 h{-18 * toe} z"
        )
        return (
            f'<g class="rc-leg rc-leg-{side}">'
            f'<rect class="rc-white" x="{x}" y="71" width="8" height="33"'
            ' rx="3.5"/>'
            f'<path class="rc-shoe rc-shoe-{side}" d="{shoe}"/>'
            "</g>"
        )

    def arm(*, x: int, side: str) -> str:
        return (
            f'<g class="rc-arm rc-arm-{side}">'
            f'<rect class="rc-white" x="{x}" y="43" width="7" height="27"'
            ' rx="3.5"/>'
            f'<circle cx="{x + 3.5}" cy="71" r="3.2" fill="#a8693f"/>'
            "</g>"
        )

    return (
        '<svg class="rc-dancer" viewBox="0 0 70 112" aria-hidden="true">'
        '<ellipse class="rc-shadow" cx="35" cy="108.5" rx="17" ry="2.5"/>'
        '<g class="rc-moves">'
        + leg(x=26, side="left", toe=-1)
        + leg(x=36, side="right", toe=1)
        + '<g class="rc-top">'
        + arm(x=17, side="left")
        + arm(x=46, side="right")
        + '<g class="rc-head">'
        f'<image href="{art_base}/drake-head.png" x="18" y="2" width="44"'
        ' height="44" transform="translate(80 0) scale(-1 1)"/>'
        "</g>"
        '<rect class="rc-white" x="22" y="40" width="26" height="35" rx="8"/>'
        '<path d="M27 62 h16 v8 h-16 z" fill="none" stroke="#c9cdd5"'
        ' stroke-width="1.1"/>'
        '<path d="M29 43 q6 8 12 0" fill="none" stroke="#d4a72c"'
        ' stroke-width="1.5"/>'
        "</g>"
        "</g>"
        "</svg>"
    )


@typechecked
def route_car_html(
    *,
    art_base: str = ART_BASE,
    back_seat: str | None = BACK_SEAT_IMAGE,
    back_seat_wobble: bool = BACK_SEAT_WOBBLE,
    plate: str = PLATE_TEXT,
    warn: Callable[[str], None] = print,
) -> str:
    """The little road with the car and the dancer, for the bottom of a
    step; the arguments as in ``car_svg``."""
    rider = (
        "a puppet staring from the back seat"
        if back_seat_file(image=back_seat, warn=lambda _: None) is None
        else "a second rider on the back seat"
    )
    label = (
        "A white convertible drives out of the box to the right, comes back"
        f" and leaves on the left: 50 Cent at the wheel, {rider}, Drake's"
        f" head on the wheels, the plate {_esc(plate)} and Drake"
        " crip-walking just behind it."
    )
    return (
        f'<figure class="route-car" role="img" aria-label="{label}">\n'
        '<div class="rc-convoy">\n'
        f"{dancer_svg(art_base=art_base)}\n"
        + car_svg(
            art_base=art_base,
            back_seat=back_seat,
            back_seat_wobble=back_seat_wobble,
            plate=plate,
            warn=warn,
        )
        + "\n</div>\n</figure>\n"
    )


@typechecked
def route_car_css() -> str:
    """Styles and motion of the car (appended to the site stylesheet)."""
    return """
/* ---- The little car in the last step of "Starting from nothing"
        (route_car.py) ---- */
.route-car {
  position: relative; height: 4.4rem; margin: 0.7rem 0 0;
  overflow: hidden; background: var(--bg);
  border: 1px solid var(--border); border-radius: 6px;
}
.flow-step-body > .route-car { grid-column: 1 / -1; }
.route-car::after {
  content: ""; position: absolute; left: 0; right: 0; bottom: 0;
  height: 0.6rem; background:
    repeating-linear-gradient(
      90deg, #e9ecef 0 0.8rem, transparent 0.8rem 1.6rem
    ) 0 50% / 100% 1px no-repeat,
    #3b4048;
}
.rc-convoy {
  position: absolute; bottom: 0.18rem; left: 0.5rem; z-index: 1;
  height: 3.5rem; display: flex; align-items: flex-end;
  animation: rc-drive 16s linear infinite;
}
.rc-convoy svg {
  display: block; height: 100%; width: auto; overflow: visible;
}
/* Drake walks a little behind the car: further back on the road. */
.rc-dancer {
  margin-right: -0.25rem; transform: translateY(-0.1rem) scale(0.95);
}
.rc-car { position: relative; }
.rc-shadow { fill: #000; opacity: 0.22; }
.rc-paint { fill: url(#rc-paint); stroke: #8a93a3; stroke-width: 1.4; }
.rc-line { stroke: #b5bcc8; stroke-width: 1; }
.rc-strip { stroke: #b9c0cc; stroke-width: 1.6; stroke-linecap: round; }
.rc-chrome { fill: #b9c0cc; }
.rc-plate { fill: #fdfcf3; stroke: #2b2f36; stroke-width: 1.6; }
.rc-plate-text {
  fill: #1c2a80; font: 800 17px/1 "Arial Narrow", Arial, Helvetica,
    sans-serif;
  letter-spacing: 0.5px;
}
.rc-glass {
  fill: rgba(170, 205, 235, 0.55); stroke: #7c8696; stroke-width: 1.4;
  stroke-linejoin: round;
}
.rc-seat { fill: #efe8da; stroke: #c4b9a3; stroke-width: 1; }
.rc-white { fill: #fbfbf9; stroke: #b3b8c2; stroke-width: 1; }
.rc-shoe { fill: #ffffff; stroke: #8e95a1; stroke-width: 1; }

.rc-body, .rc-wheel, .rc-rider, .rc-moves, .rc-top, .rc-head, .rc-arm,
.rc-leg, .rc-shoe, .rc-plate-text { transform-box: fill-box; }
.rc-body { animation: rc-idle 0.45s ease-in-out infinite; }
.rc-wheel {
  transform-origin: center; animation: rc-spin 16s linear infinite;
}
.rc-rider {
  transform-origin: 50% 100%; animation: rc-nod 0.8s ease-in-out infinite;
}
.rc-rider-2 { animation-delay: -0.3s; }
/* BACK_SEAT_WOBBLE = False: the back-seat rider sits still. */
.rc-rider.rc-still { animation: none; }
/* The plate turns back whenever the car drives to the left. */
.rc-plate-text {
  transform-origin: center; animation: rc-unflip 16s linear infinite;
}

/* The crip walk: eight counts of 0.2 s.  Heel-toe swivels while sliding
   right and back, then a heel tap out to each side. */
.rc-moves {
  transform-origin: 50% 100%;
  animation: rc-cw-slide 1.6s ease-in-out infinite;
}
.rc-top {
  transform-origin: 50% 100%;
  animation: rc-cw-lean 1.6s ease-in-out infinite;
}
.rc-head {
  transform-origin: 50% 90%; animation: rc-nod 0.4s ease-in-out infinite;
}
.rc-arm { transform-origin: 50% 5%; }
.rc-arm-left { animation: rc-cw-arm-left 1.6s ease-in-out infinite; }
.rc-arm-right { animation: rc-cw-arm-right 1.6s ease-in-out infinite; }
.rc-leg { transform-origin: 50% 3%; }
.rc-leg-left { animation: rc-cw-leg-left 1.6s ease-in-out infinite; }
.rc-leg-right { animation: rc-cw-leg-right 1.6s ease-in-out infinite; }
/* Each shoe turns on its heel: toes out, toes in. */
.rc-shoe-left {
  transform-origin: 82% 60%;
  animation: rc-cw-foot-left 1.6s cubic-bezier(.7, 0, .3, 1) infinite;
}
.rc-shoe-right {
  transform-origin: 18% 60%;
  animation: rc-cw-foot-right 1.6s cubic-bezier(.7, 0, .3, 1) infinite;
}

/* Parked on the left; out to the right; back across the box and out on
   the left; in from the left to park again.  It turns round out of
   sight. */
@keyframes rc-drive {
  0%, 6% {
    left: 0.5rem; transform: translateX(0) scaleX(1);
    animation-timing-function: ease-in;
  }
  38%, 42% { left: calc(100% + 1rem); transform: translateX(0) scaleX(1); }
  42.1% {
    left: calc(100% + 1rem); transform: translateX(0) scaleX(-1);
    animation-timing-function: linear;
  }
  74%, 78% { left: -1rem; transform: translateX(-100%) scaleX(-1); }
  78.1% {
    left: -1rem; transform: translateX(-100%) scaleX(1);
    animation-timing-function: ease-out;
  }
  92%, 100% { left: 0.5rem; transform: translateX(0) scaleX(1); }
}
/* The wheels turn only while the car moves. */
@keyframes rc-spin {
  0%, 6% { transform: rotate(0deg); animation-timing-function: ease-in; }
  38%, 42.1% {
    transform: rotate(8640deg); animation-timing-function: linear;
  }
  74%, 78.1% {
    transform: rotate(17280deg); animation-timing-function: ease-out;
  }
  92%, 100% { transform: rotate(18720deg); }
}
/* In step with the turns of rc-drive. */
@keyframes rc-unflip {
  0%, 42% { transform: scaleX(1); }
  42.1%, 78% { transform: scaleX(-1); }
  78.1%, 100% { transform: scaleX(1); }
}
@keyframes rc-idle {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-0.8px); }
}
@keyframes rc-nod {
  0%, 100% { transform: rotate(-4deg); }
  50% { transform: rotate(4deg); }
}
@keyframes rc-cw-slide {
  0%, 50%, 100% { transform: translate(0, 0); }
  12.5% { transform: translate(3px, 2px); }
  25% { transform: translate(6px, 0); }
  37.5% { transform: translate(3px, 2px); }
  62.5% { transform: translate(-2px, 2px); }
  75% { transform: translate(-4px, 0); }
  87.5% { transform: translate(-2px, 2px); }
}
@keyframes rc-cw-lean {
  0%, 50%, 100% { transform: rotate(0deg); }
  25% { transform: rotate(-5deg); }
  62.5% { transform: rotate(5deg); }
  87.5% { transform: rotate(-5deg); }
}
@keyframes rc-cw-foot-left {
  0%, 25%, 50%, 62.5%, 87.5%, 100% { transform: scaleX(1); }
  12.5%, 37.5%, 75% { transform: scaleX(-1); }
}
@keyframes rc-cw-foot-right {
  0%, 25%, 50%, 75%, 100% { transform: scaleX(1); }
  12.5%, 37.5%, 87.5% { transform: scaleX(-1); }
}
/* Positive turns a hanging leg or arm to the left of the picture. */
@keyframes rc-cw-leg-left {
  0%, 75%, 100% { transform: rotate(0deg); }
  25% { transform: rotate(-6deg); }
  81%, 87.5% { transform: rotate(30deg); }
  95% { transform: rotate(0deg); }
}
@keyframes rc-cw-leg-right {
  0%, 50%, 100% { transform: rotate(0deg); }
  25% { transform: rotate(10deg); }
  56%, 62.5% { transform: rotate(-30deg); }
  70% { transform: rotate(0deg); }
}
@keyframes rc-cw-arm-left {
  0%, 50%, 100% { transform: rotate(8deg); }
  25% { transform: rotate(24deg); }
  62.5% { transform: rotate(-6deg); }
  81%, 87.5% { transform: rotate(48deg); }
}
@keyframes rc-cw-arm-right {
  0%, 50%, 100% { transform: rotate(-8deg); }
  25% { transform: rotate(10deg); }
  56%, 62.5% { transform: rotate(-48deg); }
  81%, 87.5% { transform: rotate(6deg); }
}
.route-car:hover * { animation-play-state: paused; }
@media (prefers-reduced-motion: reduce) {
  .route-car * { animation: none !important; }
}
"""
