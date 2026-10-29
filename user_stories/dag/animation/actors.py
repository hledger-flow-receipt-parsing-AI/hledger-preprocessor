"""The cast and props of the story animations, drawn in the selfprivacy.org
doodle style (``style``).  Every function returns an SVG fragment drawn
around its own origin; scenes place and move them."""

from __future__ import annotations

from typeguard import typechecked

from .style import (
    INK,
    c,
    circle,
    dot,
    ellipse,
    hatch,
    line,
    path,
    rect,
    text,
)


@typechecked
def g(
    *, body: str, x: float = 0, y: float = 0, s: float = 1, extra: str = ""
) -> str:
    """Place a fragment: translate, then scale."""
    tf = f"translate({x:.1f},{y:.1f})" + (f" scale({s:.3f})" if s != 1 else "")
    return f'<g transform="{tf}"{extra}>{body}</g>'


# --- people ------------------------------------------------------------------
@typechecked
def grandma_head(*, blink: bool = False) -> str:
    """Head with white hair in a bun, round glasses and rosy cheeks;
    origin at the chin."""
    eyes = (
        line(x1=-9.5, y1=-21, x2=-5.5, y2=-21, width=2)
        + line(x1=5.5, y1=-21, x2=9.5, y2=-21, width=2)
        if blink
        else dot(cx=-7.5, cy=-21, r=1.8) + dot(cx=7.5, cy=-21, r=1.8)
    )
    return (
        circle(cx=0, cy=-41, r=8, fill="hair", seed=11)  # bun
        + circle(cx=0, cy=-20, r=17, fill="skin", seed=12)
        + path(
            d=(
                "M-17,-22 C-18,-36 -8,-40 0,-39 C9,-40 18,-35 17,-22"
                " C12,-30 4,-31 0,-28 C-5,-31 -12,-30 -17,-22Z"
            ),
            fill="hair",
            seed=13,
        )
        + circle(cx=-7.5, cy=-21, r=5.2, fill="none", seed=None, width=2)
        + circle(cx=7.5, cy=-21, r=5.2, fill="none", seed=None, width=2)
        + line(x1=-2.3, y1=-21.5, x2=2.3, y2=-21.5, width=2)
        + eyes
        + '<circle cx="-11" cy="-12" r="3.4" fill="#eaa0a0" opacity="0.8"/>'
        + '<circle cx="11" cy="-12" r="3.4" fill="#eaa0a0" opacity="0.8"/>'
        + path(d="M-5,-9 Q0,-5 5,-9", seed=None, width=2.2)
    )


@typechecked
def grandma_body(*, sweater: str = "sage") -> str:
    """Body from the feet (origin) up to the neck at y=-92, without arms."""
    return (
        ellipse(cx=-9, cy=-2, rx=8, ry=4, fill="steel", seed=21)
        + ellipse(cx=9, cy=-2, rx=8, ry=4, fill="steel", seed=22)
        + line(x1=-8, y1=-4, x2=-8, y2=-24)
        + line(x1=8, y1=-4, x2=8, y2=-24)
        + path(d="M-24,-22 L24,-22 L16,-58 L-16,-58Z", fill="steel", seed=23)
        + hatch(x=-12, y=-40, n=3, step=6, length=8, angle=70, colour="#ffffff")
        + path(
            d="M-19,-56 C-24,-74 -21,-88 -9,-92 L9,-92 C21,-88 24,-74 19,-56Z",
            fill=sweater,
            seed=24,
        )
        + hatch(x=-6, y=-80, n=3, step=5, length=7, angle=65)
        + rect(x=-4.5, y=-97, w=9, h=7, r=2, fill="skin", seed=None)
    )


@typechecked
def arm(
    *,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    sleeve: str = "sage",
    bend: float = 0,
) -> str:
    """A sleeve from the shoulder (x0, y0) to the hand (x1, y1)."""
    mx, my = (x0 + x1) / 2 + bend, (y0 + y1) / 2 + abs(bend) * 0.4
    return (
        path(
            d=f"M{x0:.1f},{y0:.1f} Q{mx:.1f},{my:.1f} {x1:.1f},{y1:.1f}",
            seed=None,
            width=13,
        ).replace(f'stroke="{INK}"', 'stroke="#2b1d4c"')
        + path(
            d=f"M{x0:.1f},{y0:.1f} Q{mx:.1f},{my:.1f} {x1:.1f},{y1:.1f}",
            seed=None,
            width=8,
        ).replace(f'stroke="{INK}"', f'stroke="{c(name=sleeve)}"')
        + circle(cx=x1, cy=y1, r=5.5, fill="skin", seed=None, width=2.4)
    )


@typechecked
def grandma(*, sweater: str = "sage", left_arm: bool = True) -> str:
    """Grandma standing, origin between her feet; the right arm is left to
    the scene so it can reach for things."""
    body = grandma_body(sweater=sweater)
    if left_arm:
        body += arm(x0=-15, y0=-84, x1=-24, y1=-56, sleeve=sweater, bend=-6)
    return body + g(body=grandma_head(), y=-95)


# --- robot cashier -----------------------------------------------------------
@typechecked
def robot_head(*, happy: bool = True) -> str:
    """Square head with a dark screen face and a ball antenna; origin at the
    neck."""
    eyes = (
        path(d="M-10,-26 Q-7,-31 -4,-26", seed=None, width=2.4).replace(
            f'stroke="{INK}"', 'stroke="#88c0d0"'
        )
        + path(d="M4,-26 Q7,-31 10,-26", seed=None, width=2.4).replace(
            f'stroke="{INK}"', 'stroke="#88c0d0"'
        )
        if happy
        else (
            '<circle cx="-7" cy="-27" r="2.6" fill="#88c0d0"/>'
            '<circle cx="7" cy="-27" r="2.6" fill="#88c0d0"/>'
        )
    )
    return (
        line(x1=0, y1=-38, x2=0, y2=-50)
        + circle(cx=0, cy=-53, r=4.5, fill="clay", seed=31)
        + rect(x=-23, y=-40, w=46, h=36, r=8, fill="ice", seed=32)
        + rect(x=-16, y=-35, w=32, h=24, r=6, fill=INK, seed=None)
        + eyes
        + path(d="M-6,-18 Q0,-14 6,-18", seed=None, width=2.2).replace(
            f'stroke="{INK}"', 'stroke="#88c0d0"'
        )
        + rect(x=-27, y=-28, w=5, h=11, r=2, fill="clay", seed=None, width=2)
        + rect(x=22, y=-28, w=5, h=11, r=2, fill="clay", seed=None, width=2)
    )


@typechecked
def robot_body() -> str:
    """Torso from the counter top (origin) up to the neck at y=-50."""
    return (
        rect(x=-24, y=-50, w=48, h=52, r=9, fill="teal", seed=33)
        + rect(x=-12, y=-40, w=24, h=16, r=3, fill="ice", seed=None, width=2)
        + dot(cx=-6, cy=-32, r=2.4, fill="#d08770")
        + dot(cx=0, cy=-32, r=2.4, fill="#ffd84d")
        + dot(cx=6, cy=-32, r=2.4, fill="#a3be8c")
        + hatch(x=-16, y=-16, n=3, step=5, length=8, angle=70)
        + rect(x=-5, y=-56, w=10, h=8, r=2, fill="steel", seed=None, width=2)
    )


@typechecked
def robot_arm(*, x0: float, y0: float, x1: float, y1: float) -> str:
    """Bendy metal arm with a round hand."""
    mx, my = (x0 + x1) / 2, max(y0, y1) + 8
    return path(
        d=f"M{x0:.1f},{y0:.1f} Q{mx:.1f},{my:.1f} {x1:.1f},{y1:.1f}",
        seed=None,
        width=4,
    ) + circle(cx=x1, cy=y1, r=5, fill="clay", seed=None, width=2.4)


@typechecked
def robot() -> str:
    """Robot cashier behind a counter: origin at the counter top."""
    return (
        robot_body()
        + robot_arm(x0=-22, y0=-38, x1=-36, y1=-14)
        + g(body=robot_head(), y=-52)
    )


# --- places ------------------------------------------------------------------
@typechecked
def counter(*, w: float = 170, h: float = 44, sign: str = "") -> str:
    """Shop counter, origin at the top-left corner of its top."""
    out = (
        rect(x=0, y=0, w=w, h=h, r=4, fill="salmon", seed=41)
        + line(x1=6, y1=9, x2=w - 6, y2=9, width=2)
        + hatch(x=14, y=18, n=4, step=8, length=12, angle=70)
        + hatch(x=w - 50, y=20, n=3, step=8, length=12, angle=70)
    )
    if sign:
        size = 10.5 if len(sign) <= 12 else 9.0
        sw = min(w - 24, max(88, len(sign) * size * 0.68 + 18))
        out += rect(
            x=w / 2 - sw / 2, y=17, w=sw, h=20, r=6, fill="cream", seed=42
        )
        out += text(x=w / 2, y=31.5, s=sign, size=size)
    return out


@typechecked
def shelf(*, w: float = 150) -> str:
    """Shop shelf with jars and bottles, origin at the shelf's left end."""
    goods: list[str] = [line(x1=0, y1=0, x2=w, y2=0)]
    x = 8.0
    fills = ["butter", "green", "clay", "ice", "mauve", "sun"]
    for k in range(7):
        f = fills[k % len(fills)]
        if k % 3 == 1:
            goods.append(rect(x=x, y=-30, w=12, h=30, r=3, fill=f, seed=50 + k))
            goods.append(
                rect(
                    x=x + 3,
                    y=-36,
                    w=6,
                    h=7,
                    r=1.5,
                    fill="white",
                    seed=None,
                    width=2,
                )
            )
            x += 20
        else:
            goods.append(rect(x=x, y=-20, w=16, h=20, r=4, fill=f, seed=50 + k))
            goods.append(
                rect(
                    x=x - 1,
                    y=-25,
                    w=18,
                    h=6,
                    r=2,
                    fill="white",
                    seed=None,
                    width=2,
                )
            )
            x += 24
    return "".join(goods)


@typechecked
def bank() -> str:
    """Bank building with columns, origin at the middle of its steps."""
    cols = "".join(
        rect(x=x, y=-62, w=10, h=50, r=2, fill="white", seed=60 + i)
        for i, x in enumerate((-44, -20, 10, 34))
    )
    return (
        rect(x=-60, y=-12, w=120, h=12, r=2, fill="ice", seed=61)
        + rect(x=-52, y=-66, w=104, h=56, r=2, fill="ice", seed=62)
        + cols
        + path(d="M-62,-66 L0,-100 L62,-66Z", fill="salmon", seed=63)
        + rect(x=-24, y=-91, w=48, h=14, r=4, fill="cream", seed=None, width=2)
        + text(x=0, y=-80.5, s="BANK", size=10)
        + hatch(x=-40, y=-74, n=3, step=7, length=6, angle=20)
    )


@typechecked
def cash_machine(*, screen: str = "") -> str:
    """Cash machine in a wall, origin at the bottom middle."""
    return (
        rect(x=-48, y=-120, w=96, h=120, r=6, fill="ice", seed=70)
        + rect(x=-34, y=-108, w=68, h=40, r=4, fill="steel", seed=71)
        + (
            text(x=0, y=-84, s=screen, size=11, fill="#ffffff")
            if screen
            else ""
        )
        + "".join(
            rect(
                x=-30 + (k % 3) * 12,
                y=-60 + (k // 3) * 10,
                w=9,
                h=7,
                r=2,
                fill="white",
                seed=None,
                width=1.8,
            )
            for k in range(9)
        )
        + rect(x=12, y=-58, w=20, h=6, r=2, fill=INK, seed=None, width=1.5)
        + rect(x=-30, y=-24, w=60, h=8, r=3, fill=INK, seed=None, width=1.5)
        + hatch(x=-40, y=-10, n=4, step=7, length=6, angle=60)
    )


# --- props -------------------------------------------------------------------
@typechecked
def ginger_beer() -> str:
    """Organic ginger beer bottle with a leaf label; origin at the bottom."""
    return (
        path(
            d=(
                "M-9,0 L-9,-28 C-9,-34 -4,-36 -4,-42 L-4,-50 L4,-50 L4,-42"
                " C4,-36 9,-34 9,-28 L9,0Z"
            ),
            fill="amber",
            seed=80,
        )
        + rect(x=-5.5, y=-55, w=11, h=6, r=1.5, fill="sun", seed=None, width=2)
        + rect(x=-9, y=-24, w=18, h=13, r=2, fill="cream", seed=None, width=2)
        + path(
            d="M-4,-14 C-4,-21 3,-23 5,-21 C5,-15 0,-13 -4,-14Z",
            fill="green",
            seed=None,
            width=1.6,
        )
        + line(x1=-4, y1=-14, x2=2, y2=-19, width=1.4)
    )


@typechecked
def coffee_cup() -> str:
    """Cup on a saucer with steam; origin at the bottom."""
    return (
        ellipse(cx=0, cy=-2, rx=20, ry=4, fill="white", seed=81)
        + path(d="M-13,-6 L-11,-28 L11,-28 L13,-6Z", fill="white", seed=82)
        + path(d="M12,-24 C22,-24 22,-12 12,-12", seed=None, width=2.6)
        + rect(x=-12, y=-20, w=24, h=7, r=2, fill="clay", seed=None, width=1.8)
        + path(d="M-4,-33 C-8,-38 0,-41 -4,-46", seed=None, width=2)
        + path(d="M5,-33 C1,-38 9,-41 5,-46", seed=None, width=2)
    )


@typechecked
def plate() -> str:
    """Dinner plate with food; origin at the bottom."""
    return (
        ellipse(cx=0, cy=-6, rx=26, ry=7, fill="white", seed=83)
        + ellipse(cx=-6, cy=-10, rx=9, ry=5, fill="clay", seed=None, width=2)
        + ellipse(cx=8, cy=-10, rx=7, ry=4, fill="green", seed=None, width=2)
        + line(x1=30, y1=-2, x2=34, y2=-22, width=2.4)
    )


@typechecked
def shirt() -> str:
    """Folded T-shirt; origin at the bottom."""
    return path(
        d=(
            "M-18,0 L-18,-22 L-26,-18 L-30,-30 L-14,-40 C-8,-34 8,-34 14,-40"
            " L30,-30 L26,-18 L18,-22 L18,0Z"
        ),
        fill="mauve",
        seed=84,
    ) + hatch(x=-10, y=-18, n=3, step=6, length=7, angle=70)


@typechecked
def shopping_bag(*, with_bottle: bool = True) -> str:
    """Paper bag with an organic ginger beer sticking out; origin at the
    bottom."""
    bottle = g(body=ginger_beer(), x=6, y=-22, s=0.85) if with_bottle else ""
    return (
        bottle
        + path(d="M-14,-58 C-14,-72 -2,-72 -2,-58", seed=None, width=2)
        + path(d="M-22,0 L-26,-46 L20,-46 L24,0Z", fill="butter", seed=85)
        + path(d="M-10,-30 C-6,-36 2,-36 4,-30", seed=None, width=2)
        + hatch(x=-16, y=-20, n=3, step=6, length=8, angle=70)
    )


@typechecked
def card() -> str:
    """Bank card, origin at its centre."""
    return (
        rect(x=-17, y=-11, w=34, h=22, r=4, fill="steel", seed=86)
        + rect(x=-12, y=-5, w=8, h=6, r=1.5, fill="sun", seed=None, width=1.6)
        + line(x1=-12, y1=6, x2=10, y2=6, colour="#ffffff", width=2)
    )


@typechecked
def banknote(*, label: str = "") -> str:
    """Banknote, origin at its centre."""
    return (
        rect(x=-22, y=-12, w=44, h=24, r=3, fill="green", seed=87)
        + circle(cx=-11, cy=0, r=6, fill="sage", seed=None, width=1.8)
        + (text(x=7, y=4.5, s=label, size=10.5) if label else "")
    )


@typechecked
def coin(*, r: float = 7) -> str:
    return circle(cx=0, cy=0, r=r, fill="sun", seed=88) + circle(
        cx=0, cy=0, r=r * 0.55, fill="none", seed=None, width=1.6
    )


@typechecked
def terminal(*, amount: str = "") -> str:
    """Card terminal, origin at its bottom middle."""
    size = 8.5 if len(amount) <= 5 else 7.0
    return (
        rect(x=-19, y=-48, w=38, h=48, r=6, fill="steel", seed=89)
        + rect(x=-15, y=-42, w=30, h=15, r=3, fill="ice", seed=None, width=2)
        + (text(x=0, y=-31.5, s=amount, size=size) if amount else "")
        + "".join(
            dot(cx=-7 + (k % 3) * 7, cy=-18 + (k // 3) * 7, r=2, fill="#ffffff")
            for k in range(6)
        )
    )


@typechecked
def picture(*, ref: str, x: float, y: float, w: float, h: float) -> str:
    """The story's real receipt image, drawn once per animation as a
    ``<symbol>`` (see ``render``) and placed here by reference."""
    return (
        f'<use href="{ref}" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}"'
        f' height="{h:.1f}"/>'
    )


@typechecked
def receipt_paper(
    *, h: float = 64, image: str = "", aspect: float = 0.72
) -> str:
    """Receipt with a torn bottom edge; origin at the top middle.  With
    *image* (a data URI of the story's real receipt) the paper shows that
    receipt; *aspect* is its width / height."""
    w = round(h * aspect, 1)
    teeth = max(int(w / 6), 4)
    step = w / teeth
    zig = " ".join(
        f"L{w / 2 - (i + 0.5) * step:.1f},{h + 4:.1f}"
        f" L{w / 2 - (i + 1) * step:.1f},{h:.1f}"
        for i in range(teeth)
    )
    paper = path(
        d=f"M{-w / 2:.1f},0 L{w / 2:.1f},0 L{w / 2:.1f},{h:.1f} {zig} Z",
        fill="white",
        seed=90,
    )
    if image:
        inner = picture(ref=image, x=-w / 2 + 1.5, y=1.5, w=w - 3, h=h - 3)
    else:
        inner = "".join(
            line(
                x1=-w / 2 + 6,
                y1=9 + k * 8,
                x2=-w / 2 + 6 + w * (0.62 if k % 2 else 0.4),
                y2=9 + k * 8,
                width=2,
            )
            for k in range(int((h - 18) / 8))
        )
    return paper + inner


@typechecked
def statement(*, rows: int = 5, hot_row: int = 2, hot_text: str = "") -> str:
    """Bank statement sheet with rows; one row lights up.  Origin at the top
    middle."""
    out = [
        rect(x=-46, y=0, w=92, h=22 + rows * 13, r=4, fill="white", seed=91),
        rect(x=-40, y=6, w=40, h=7, r=3.5, fill="clay", seed=None, width=0),
    ]
    for k in range(rows):
        y = 18 + k * 13
        fill = "#ffd84d" if k == hot_row else "#8fbcbb"
        wbar = 80 if k == hot_row else (60 + 13 * (k % 2))
        out.append(
            f'<rect x="-40" y="{y}" width="{wbar}" height="8" rx="4"'
            f' fill="{fill}"/>'
        )
        if k == hot_row and hot_text:
            out.append(text(x=0, y=y + 7, s=hot_text, size=7.5, weight=700))
    return "".join(out)


@typechecked
def phone(*, screen: str = "") -> str:
    """Phone, origin at its centre; *screen* is drawn on the screen."""
    return (
        rect(x=-20, y=-36, w=40, h=72, r=7, fill="white", seed=92)
        + line(x1=-7, y1=-30, x2=7, y2=-30, width=2)
        + screen
    )


@typechecked
def flash() -> str:
    """Camera flash burst, origin at its centre."""
    pts = []
    import math

    for k in range(16):
        r = 18 if k % 2 == 0 else 7
        a = math.pi * 2 * k / 16
        pts.append(f"{math.cos(a) * r:.1f},{math.sin(a) * r:.1f}")
    return (
        f'<polygon points="{" ".join(pts)}" fill="#ffd84d" stroke="{INK}"'
        ' stroke-width="2" stroke-linejoin="round"/>'
    )


@typechecked
def laptop(*, screen: str = "") -> str:
    """Laptop, origin at the bottom middle of its base."""
    return (
        rect(x=-62, y=-86, w=124, h=78, r=6, fill="white", seed=93)
        + screen
        + path(d="M-74,0 L-64,-10 L64,-10 L74,0Z", fill="ice", seed=94)
        + line(x1=-12, y1=-4, x2=12, y2=-4, width=2)
    )


@typechecked
def folder(*, label: str = "receipts") -> str:
    """Folder, origin at the bottom middle."""
    return (
        path(
            d="M-36,0 L-36,-44 L-12,-44 L-6,-36 L36,-36 L36,0Z",
            fill="butter",
            seed=95,
        )
        + rect(x=-36, y=-30, w=72, h=30, r=3, fill="sun", seed=96)
        + text(x=0, y=-11, s=label, size=9)
    )


@typechecked
def book(*, lines_shown: int = 3) -> str:
    """Open money book, origin at the bottom middle."""
    out = [
        path(
            d="M0,-6 C-20,-14 -40,-10 -56,-4 L-56,-58 C-40,-64 -20,-68 0,-60Z",
            fill="white",
            seed=97,
        ),
        path(
            d="M0,-6 C20,-14 40,-10 56,-4 L56,-58 C40,-64 20,-68 0,-60Z",
            fill="white",
            seed=98,
        ),
        path(
            d=(
                "M-60,0 L-60,-6 C-40,-12 -20,-12 0,-6 C20,-12 40,-12 60,-6"
                " L60,0Z"
            ),
            fill="mauve",
            seed=99,
        ),
    ]
    for k in range(lines_shown):
        y = -48 + k * 11
        out.append(line(x1=-46, y1=y + 2, x2=-12, y2=y - 2, width=2))
        out.append(
            line(x1=12, y1=y - 2, x2=44, y2=y + 2, colour="#5e81ac", width=2)
        )
    return "".join(out)


@typechecked
def pie(*, r: float = 34) -> str:
    """Pie chart of spending, origin at its centre."""
    return (
        circle(cx=0, cy=0, r=r, fill="teal", seed=100)
        + path(
            d=f"M0,0 L0,{-r} A{r},{r} 0 0 1 {r * 0.87:.1f},{r * 0.5:.1f}Z",
            fill="sun",
            seed=None,
            width=2.4,
        )
        + path(
            d=(
                f"M0,0 L{r * 0.87:.1f},{r * 0.5:.1f} A{r},{r} 0 0 1"
                f" {-r * 0.5:.1f},{r * 0.87:.1f}Z"
            ),
            fill="clay",
            seed=None,
            width=2.4,
        )
    )


@typechecked
def bars() -> str:
    """Bar chart, origin at the bottom left."""
    heights = [26, 44, 18, 36]
    fills = ["#8fbcbb", "#d08770", "#a3be8c", "#ffd84d"]
    return line(x1=0, y1=0, x2=74, y2=0) + "".join(
        f'<rect x="{6 + k * 17}" y="{-h}" width="11" height="{h}" rx="2"'
        f' fill="{fills[k]}" stroke="{INK}" stroke-width="2"/>'
        for k, h in enumerate(heights)
    )


@typechecked
def jar(*, label: str, fill: str = "ice") -> str:
    """Storage jar with a label, origin at the bottom middle."""
    return (
        path(
            d="M-18,0 L-20,-34 C-20,-40 20,-40 20,-34 L18,0Z",
            fill=fill,
            seed=101,
        )
        + rect(x=-17, y=-46, w=34, h=8, r=3, fill="clay", seed=None, width=2)
        + rect(
            x=-18, y=-27, w=36, h=13, r=3, fill="white", seed=None, width=1.8
        )
        + text(x=0, y=-17.5, s=label[:12], size=7.5 if len(label) <= 8 else 5.8)
    )


@typechecked
def piggy(*, label: str = "") -> str:
    """Piggy bank, origin at the bottom middle."""
    return (
        ellipse(cx=0, cy=-24, rx=30, ry=21, fill="skin", seed=102)
        + path(d="M-8,-44 L-4,-54 L4,-44Z", fill="skin", seed=None, width=2.4)
        + rect(x=-18, y=-8, w=8, h=9, r=2, fill="skin", seed=None, width=2.4)
        + rect(x=10, y=-8, w=8, h=9, r=2, fill="skin", seed=None, width=2.4)
        + ellipse(cx=30, cy=-24, rx=6, ry=7, fill="cheek", seed=None, width=2.4)
        + dot(cx=29, cy=-25, r=1.4)
        + dot(cx=32, cy=-23, r=1.4)
        + dot(cx=14, cy=-31, r=2)
        + line(x1=-8, y1=-44, x2=6, y2=-44, width=3)
        + (text(x=-4, y=-19, s=label, size=9.5) if label else "")
    )


@typechecked
def wallet() -> str:
    """Wallet, origin at its centre."""
    return (
        rect(x=-20, y=-13, w=40, h=26, r=5, fill="clay", seed=103)
        + path(
            d="M4,-8 L20,-8 L20,8 L4,8 C0,8 0,-8 4,-8Z",
            fill="amber",
            seed=None,
            width=2.4,
        )
        + dot(cx=10, cy=0, r=2.4, fill="#ffd84d")
    )


@typechecked
def bubble(*, w: float, h: float, tail: str = "left") -> str:
    """Speech bubble, origin at the top-left; tail at the bottom left/right."""
    tx = 14 if tail == "left" else w - 14
    return path(
        d=(
            f"M8,0 L{w - 8},0 Q{w},0 {w},8"
            f" L{w},{h - 8} Q{w},{h} {w - 8},{h} L{tx + 8},{h}"
            f" L{tx - 2},{h + 10} L{tx},{h} L8,{h} Q0,{h} 0,{h - 8} L0,8"
            " Q0,0 8,0Z"
        ),
        fill="white",
        seed=104,
    )


@typechecked
def check(*, size: float = 16) -> str:
    """Green tick with an ink outline, origin at its centre."""
    s = size / 16
    d = f"M{-8 * s:.1f},0 L{-2 * s:.1f},{6 * s:.1f} L{9 * s:.1f},{-7 * s:.1f}"
    return "".join(
        f'<path d="{d}" fill="none" stroke="{colour}"'
        f' stroke-width="{width * s:.1f}" stroke-linecap="round"'
        ' stroke-linejoin="round"/>'
        for colour, width in ((INK, 7), ("#a3be8c", 3.6))
    )


@typechecked
def gear(*, r: float = 16, fill: str = "teal") -> str:
    """Gear wheel, origin at its centre."""
    import math

    pts = []
    for k in range(24):
        rr = r if (k // 2) % 2 == 0 else r * 0.78
        a = 2 * math.pi * k / 24
        pts.append(f"{math.cos(a) * rr:.1f},{math.sin(a) * rr:.1f}")
    return (
        f'<polygon points="{" ".join(pts)}" fill="{c(name=fill)}"'
        f' stroke="{INK}"'
        ' stroke-width="2.6" stroke-linejoin="round"/>'
        + circle(cx=0, cy=0, r=r * 0.32, fill="white", seed=None, width=2.4)
    )


@typechecked
def house() -> str:
    """Little house (her own computer at home), origin at the bottom middle."""
    return (
        rect(x=-36, y=-46, w=72, h=46, r=3, fill="cream", seed=105)
        + path(d="M-46,-42 L0,-80 L46,-42Z", fill="steel", seed=106)
        + rect(x=-10, y=-24, w=20, h=24, r=2, fill="clay", seed=None, width=2.4)
        + rect(x=16, y=-36, w=12, h=10, r=2, fill="sun", seed=None, width=2.2)
        + rect(x=22, y=-90, w=8, h=16, r=1, fill="clay", seed=None, width=2.2)
    )


@typechecked
def lock() -> str:
    """Padlock, origin at the bottom middle."""
    return (
        path(
            d="M-9,-22 L-9,-30 C-9,-40 9,-40 9,-30 L9,-22",
            seed=None,
            width=3.4,
        )
        + rect(x=-14, y=-23, w=28, h=23, r=4, fill="sun", seed=107)
        + dot(cx=0, cy=-12, r=2.6)
    )
