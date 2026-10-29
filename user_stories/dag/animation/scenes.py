"""The scene components of the story animations.

Each builder draws one small step of grandma's story on a 480 x 232 stage
and returns a ``Scene``.  ``Ctx`` carries what is known about the story:
the plain values of its real scenario run (``facts``; empty for stories
without one) and the labels of its own DAG nodes.  Numbers are drawn only
when they come from there; otherwise the scene shows none.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from typeguard import typechecked

from . import actors as a
from .render import Scene, Stage
from .style import INK, c, text

GROUND = 218


@typechecked
@dataclass
class Ctx:
    """What a scene may show about its story."""

    uid: str
    section: str = ""
    facts: dict[str, str] = field(default_factory=dict)
    payment: str = "card"  # card | cash | split | withdrawal | return
    item: str = (
        "ginger_beer"  # ginger_beer | groceries | coffee | dinner | clothes
    )
    shop: str = ""
    receipt_image: str = ""  # "#<uid>-receipt": the story's real receipt
    receipt_data: str = ""  # its data URI, drawn once in <defs>
    accounts: list[tuple[str, str]] = field(
        default_factory=list
    )  # (kind, label)
    categories: list[str] = field(default_factory=list)
    opening: str = ""
    statement_row: str = ""
    journal_line: str = ""
    questions: list[tuple[str, str]] = field(default_factory=list)  # (id, text)
    receipt_size: tuple[int, int] = (0, 0)  # pixel size of the receipt image
    receipt_boxes: dict[str, list[dict[str, float]]] = field(
        default_factory=dict
    )
    answers: list[str] = field(default_factory=list)
    match: str = "found"  # found | cash | wider | choose


@typechecked
def _scene(
    *,
    ctx: Ctx,
    sid: str,
    caption: str,
    layers: tuple[str, ...],
    focus: bool,
    blob: str,
    lines: str,
) -> tuple[Scene, Stage]:
    sc = Scene(
        id=sid,
        caption=caption,
        layers=layers,
        focus=focus,
        duration=3.4 if focus else 2.4,
        design=3.4,
        blob=blob,
        lines=lines,
    )
    return sc, Stage(uid=ctx.uid, scene=sc)


@typechecked
def _pop(*, t: float, hold: float = 99) -> list[tuple[float, dict[str, float]]]:
    """Scale-in from nothing at *t* (with a little overshoot)."""
    return [
        (0, {"s": 0.0, "o": 0}),
        (t, {"s": 0.0, "o": 0}),
        (t + 0.25, {"s": 1.15, "o": 1}),
        (t + 0.4, {"s": 1.0}),
        (min(hold, 30), {"s": 1.0}),
    ]


@typechecked
def _item(*, ctx: Ctx) -> str:
    return {
        "coffee": a.coffee_cup(),
        "dinner": a.plate(),
        "clothes": a.shirt(),
        "groceries": a.shopping_bag(),
    }.get(ctx.item, a.ginger_beer())


@typechecked
def _item_words(*, ctx: Ctx) -> str:
    return {
        "coffee": "a coffee",
        "dinner": "dinner",
        "clothes": "clothes",
        "groceries": "groceries",
    }.get(ctx.item, "an organic ginger beer")


@typechecked
def _at_shop(*, ctx: Ctx) -> str:
    return f" at {ctx.shop}" if ctx.shop else ""


# --- getting ready -----------------------------------------------------------
@typechecked
def setup(*, ctx: Ctx, focus: bool, also: tuple[str, ...] = ()) -> Scene:
    """She tells the program about her bank account and wallet."""
    kinds = ctx.accounts or [("card", ""), ("wallet", "")]
    if "categories" in also or "opening" in also:
        caption = (
            "First she tells the program about her bank account, her "
            "wallet and the kinds of things she spends money on."
        )
    else:
        caption = "She tells the program which bank account and wallet she has."
    extra = tuple(
        {"categories": "categories", "opening": "start_journal"}[s]
        for s in also
    )
    sc, st = _scene(
        ctx=ctx,
        sid="setup",
        caption=caption,
        layers=(
            "config_accounts",
            "config_dir_paths",
            "config_file_names",
            "config_categorisation",
            "config_matching_algo",
        )
        + extra,
        focus=focus,
        blob="ice",
        lines="teal",
    )
    rows = ""
    for k, (kind, label) in enumerate(kinds[:3]):
        y = -76 + k * 21
        rows += a.rect(
            x=-54, y=y, w=108, h=17, r=4, fill="cream", seed=None, width=1.8
        )
        icon = (
            a.wallet()
            if kind == "wallet"
            else (a.coin(r=8) if kind == "coin" else a.card())
        )
        rows += a.g(body=icon, x=-42, y=y + 8.5, s=0.36)
        if label:
            rows += text(
                x=-30, y=y + 12, s=label[:20], size=8.6, anchor="start"
            )
    st.put(svg=a.laptop(screen=rows), x=318, y=GROUND, s=1.3)
    for k, (kind, _label) in enumerate(kinds[:3]):
        icon = (
            a.wallet()
            if kind == "wallet"
            else (a.coin(r=8) if kind == "coin" else a.card())
        )
        t0 = 0.3 + k * 0.6
        # flies from her hand to its row on the screen
        st.move(
            svg=icon,
            x=152,
            y=124,
            keys=[
                (0, {"o": 0, "x": 0, "y": 0}),
                (t0, {"o": 1, "x": 0, "y": 0}),
                (t0 + 0.6, {"x": 120, "y": -10 + k * 27, "s": 0.4, "o": 1}),
                (t0 + 0.75, {"o": 0}),
            ],
        )
        st.move(
            svg=a.check(size=12),
            x=378,
            y=GROUND - 108 + k * 27,
            keys=_pop(t=t0 + 0.65),
        )
    st.put(svg=a.grandma(), x=118, y=GROUND)
    st.move(
        svg=a.arm(x0=14, y0=-84, x1=32, y1=-78, bend=4),
        x=118,
        y=GROUND,
        keys=[
            (0, {"r": 0}),
            (0.4, {"r": -6}),
            (0.8, {"r": 0}),
            (1.2, {"r": -6}),
            (1.6, {"r": 0}),
            (2.0, {"r": -6}),
            (2.4, {"r": 0}),
        ],
        origin="0% 50%",
    )
    if "categories" in also:
        label = (ctx.categories or ["food"])[0]
        st.move(
            svg=a.jar(label=label, fill="sage"),
            x=432,
            y=GROUND,
            s=0.8,
            keys=_pop(t=2.0),
            origin="50% 100%",
        )
    return sc


@typechecked
def categories(*, ctx: Ctx, focus: bool) -> Scene:
    names = ctx.categories or ["groceries", "food", "repairs"]
    listed = ", ".join(names[:3])
    sc, st = _scene(
        ctx=ctx,
        sid="categories",
        caption=f"She makes a box for each kind of spending: {listed}.",
        layers=("categories",),
        focus=focus,
        blob="butter",
        lines="salmon",
    )
    st.put(svg=a.line(x1=150, y1=GROUND, x2=440, y2=GROUND, width=3))
    fills = ["sage", "butter", "ice", "skin"]
    for k, name in enumerate(names[:4]):
        st.move(
            svg=a.jar(label=name, fill=fills[k % 4]),
            x=180 + k * 72,
            y=GROUND,
            keys=_pop(t=0.3 + k * 0.45),
            origin="50% 100%",
        )
    st.put(svg=a.grandma(sweater="mauve"), x=78, y=GROUND)
    st.put(
        svg=a.arm(x0=14, y0=-84, x1=40, y1=-96, sleeve="mauve", bend=-4),
        x=78,
        y=GROUND,
    )
    return sc


@typechecked
def opening(*, ctx: Ctx, focus: bool) -> Scene:
    amount = ctx.opening
    caption = "She writes down how much money she starts with" + (
        f": {amount}." if amount else "."
    )
    sc, st = _scene(
        ctx=ctx,
        sid="opening",
        caption=caption,
        layers=("start_journal",),
        focus=focus,
        blob="sage",
        lines="green",
    )
    st.put(svg=a.piggy(label=amount), x=250, y=GROUND - 10, s=1.6)
    for k in range(3):
        st.move(
            svg=a.coin(r=7),
            x=246 + k * 3,
            y=60,
            keys=[
                (0, {"y": -30, "o": 0}),
                (0.3 + k * 0.5, {"y": -30, "o": 0}),
                (0.35 + k * 0.5, {"o": 1}),
                (0.9 + k * 0.5, {"y": 52, "o": 1}),
                (1.0 + k * 0.5, {"y": 56, "o": 0}),
            ],
        )
    st.put(svg=a.book(lines_shown=2), x=400, y=GROUND, s=0.6)
    return sc


# --- in the shop -------------------------------------------------------------
@typechecked
def _shop(*, ctx: Ctx, st: Stage) -> None:
    st.put(svg=a.shelf(w=180), x=262, y=66)
    st.put(svg=a.robot(), x=392, y=150)
    st.put(
        svg=a.counter(w=236, h=50, sign=(ctx.shop or "SHOP").upper()[:22]),
        x=214,
        y=150,
    )


@typechecked
def pay(*, ctx: Ctx, focus: bool) -> Scene:
    f = ctx.facts
    what = _item_words(ctx=ctx)
    if ctx.payment == "cash":
        caption = (
            f"Grandma buys {what}{_at_shop(ctx=ctx)}. She hands over "
            f"{f['handed_over']} and gets {f['change_back']} change."
            if "handed_over" in f
            else f"Grandma buys {what}{_at_shop(ctx=ctx)} and pays with cash."
        )
    elif ctx.payment == "split":
        caption = (
            f"Grandma pays a {f['paid_total']} bill: {f['paid']} "
            f"{f['pay_method']} and {f['paid_2']} {f['pay_method_2']}."
            if "paid_total" in f
            else (
                f"Grandma pays for {what}, partly by card and partly with cash."
            )
        )
    elif ctx.payment == "return":
        caption = (
            f"Grandma pays {f['paid']}{_at_shop(ctx=ctx)} by card and brings "
            f"something back for {f['returned_money']}."
            if "returned_money" in f
            else (
                "Grandma brings something back to the shop and gets money back."
            )
        )
    else:
        caption = (
            f"Grandma buys {what}{_at_shop(ctx=ctx)} and pays"
            f" {f['paid']} by card."
            if "paid" in f
            else f"Grandma buys {what} and pays by card."
        )
    sc, st = _scene(
        ctx=ctx,
        sid="pay",
        caption=caption,
        layers=("receipt_img",),
        focus=focus,
        blob="butter",
        lines="salmon",
    )
    _shop(ctx=ctx, st=st)
    st.move(
        svg=_item(ctx=ctx), x=244, y=150, keys=_pop(t=0.2), origin="50% 100%"
    )
    st.put(svg=a.grandma(), x=112, y=GROUND)
    if ctx.payment in ("card", "split", "return"):
        amount = f.get("paid", "")
        st.put(svg=a.terminal(amount=amount), x=318, y=150, s=1.15)
        st.move(
            svg=a.card(),
            x=150,
            y=126,
            s=0.9,
            keys=[
                (0, {"x": 0, "y": 0}),
                (0.5, {"x": 0, "y": 0}),
                (1.1, {"x": 168, "y": -22}),
                (1.8, {"x": 168, "y": -22}),
                (2.3, {"x": 0, "y": 0}),
            ],
        )
        st.move(svg=a.check(size=16), x=318, y=80, keys=_pop(t=1.3))
    if ctx.payment in ("cash", "split"):
        note = f.get("handed_over" if ctx.payment == "cash" else "paid_2", "")
        t0 = 0.6 if ctx.payment == "cash" else 2.2
        st.move(
            svg=a.banknote(label=note),
            x=150,
            y=132,
            s=0.95,
            keys=[
                (0, {"o": 0}),
                (t0, {"o": 1, "x": 0, "y": 0}),
                (t0 + 0.8, {"x": 205, "y": -18, "o": 1}),
                (t0 + 1.0, {"o": 0, "x": 212, "y": -18}),
            ],
        )
    if ctx.payment == "cash" and f.get("change_back"):
        for k in range(3):
            st.move(
                svg=a.coin(r=6),
                x=350 + k * 5,
                y=116,
                keys=[
                    (0, {"o": 0}),
                    (1.6 + k * 0.12, {"o": 1, "x": 0, "y": 0}),
                    (2.3 + k * 0.12, {"x": -192, "y": 12, "o": 1}),
                    (2.5 + k * 0.12, {"o": 0, "x": -196, "y": 14}),
                ],
            )
        st.move(
            svg=a.text(x=0, y=0, s=f"+{f['change_back']}", size=14),
            x=165,
            y=104,
            keys=_pop(t=2.4),
        )
    if ctx.payment == "return" and f.get("returned_money"):
        st.move(
            svg=a.banknote(label=f["returned_money"]),
            x=300,
            y=120,
            s=0.9,
            keys=[
                (0, {"o": 0}),
                (2.3, {"o": 1, "x": 0}),
                (3.1, {"x": -140, "y": 10, "o": 1}),
                (3.4, {"o": 0}),
            ],
        )
    st.move(
        svg=a.arm(x0=14, y0=-84, x1=40, y1=-88, bend=-3),
        x=112,
        y=GROUND,
        keys=[
            (0, {"r": 0}),
            (0.7, {"r": 0}),
            (1.3, {"r": -8}),
            (2.1, {"r": -8}),
            (2.6, {"r": 0}),
        ],
        origin="0% 100%",
    )
    return sc


@typechecked
def cash_machine(*, ctx: Ctx, focus: bool) -> Scene:
    f = ctx.facts
    if "withdrawn_money" in f:
        caption = (
            f"In {f.get('shop_city', 'town')}, grandma takes "
            f"{f['withdrawn_money']} out of a cash machine. Her bank pays "
            f"{f['debited_money']} for it."
        )
    else:
        caption = "Grandma takes cash out of a cash machine."
    sc, st = _scene(
        ctx=ctx,
        sid="cash_machine",
        caption=caption,
        layers=("receipt_img",),
        focus=focus,
        blob="ice",
        lines="sky",
    )
    st.put(svg=a.rect(x=250, y=36, w=170, h=182, r=4, fill="cream", seed=7))
    st.put(
        svg=a.cash_machine(screen=f.get("withdrawn_money", "")),
        x=335,
        y=GROUND - 8,
    )
    for k in range(3):
        st.move(
            svg=a.banknote(
                label=f.get("withdrawn_money", "") if k == 2 else ""
            ),
            x=335,
            y=GROUND - 28 + 0,
            s=0.8,
            keys=[
                (0, {"y": -6, "o": 0}),
                (0.6 + k * 0.25, {"y": -6, "o": 0}),
                (0.9 + k * 0.25, {"y": 16, "o": 1}),
                (1.9, {"y": 16, "o": 1}),
                (2.6, {"x": -170, "y": -40, "o": 1}),
                (2.9, {"o": 0}),
            ],
        )
    st.put(svg=a.grandma(sweater="clay"), x=128, y=GROUND)
    st.move(
        svg=a.arm(x0=14, y0=-84, x1=48, y1=-80, sleeve="clay", bend=-3),
        x=128,
        y=GROUND,
        keys=[
            (0, {"r": 0}),
            (1.8, {"r": 0}),
            (2.3, {"r": -10}),
            (2.9, {"r": 0}),
        ],
        origin="0% 100%",
    )
    if "debited_money" in f:
        st.move(svg=a.bank(), x=84, y=96, s=0.42, keys=_pop(t=2.2))
        st.move(
            svg=a.text(x=0, y=0, s=f"-{f['debited_money']}", size=12),
            x=84,
            y=108,
            keys=_pop(t=2.4),
        )
    return sc


@typechecked
def statement(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="statement",
        caption=(
            "Her bank lists the payment in a statement file. She "
            "downloads it from the bank's website."
        ),
        layers=("csv_txn",),
        focus=focus,
        blob="sage",
        lines="green",
    )
    st.put(svg=a.bank(), x=120, y=GROUND)
    rows = ctx.statement_row.split("\n") if ctx.statement_row else []
    st.move(
        svg=a.statement(rows=5, hot_row=2, hot_text=rows[0] if rows else ""),
        x=330,
        y=40,
        s=1.25,
        keys=[
            (0, {"x": -170, "y": 120, "s": 0.2, "o": 0}),
            (0.3, {"x": -170, "y": 120, "s": 0.2, "o": 1}),
            (1.3, {"x": 0, "y": 0, "s": 1.0}),
        ],
        origin="50% 0%",
    )
    if len(rows) > 1:
        st.move(
            svg=a.text(x=0, y=0, s=rows[1], size=12),
            x=330,
            y=170,
            keys=_pop(t=1.4),
        )
    st.move(svg=a.check(size=14), x=400, y=78, keys=_pop(t=1.9))
    return sc


@typechecked
def receipt(*, ctx: Ctx, focus: bool) -> Scene:
    if ctx.payment == "withdrawal":
        return _slip(ctx=ctx, focus=focus)
    sc, st = _scene(
        ctx=ctx,
        sid="receipt",
        caption="The robot cashier prints the receipt and hands it over.",
        layers=("receipt_img",),
        focus=focus,
        blob="butter",
        lines="clay",
    )
    _shop(ctx=ctx, st=st)
    st.put(
        svg=a.rect(x=300, y=130, w=48, h=20, r=4, fill="steel", seed=8)
        + a.line(x1=308, y1=134, x2=340, y2=134, width=3)
    )
    st.move(
        svg=_paper(ctx=ctx, h=78, image=ctx.receipt_image),
        x=324,
        y=54,
        keys=[
            (0, {"sy": 0.05, "o": 0}),
            (0.15, {"sy": 0.05, "o": 1}),
            (1.2, {"sy": 1.0}),
            (1.5, {"x": 0, "y": 0}),
            (2.2, {"x": -176, "y": 10, "r": -8}),
            (3.4, {"x": -176, "y": 10, "r": -8}),
        ],
        origin="50% 100%",
    )
    st.put(svg=a.grandma(), x=112, y=GROUND)
    st.put(svg=a.arm(x0=14, y0=-84, x1=34, y1=-96, bend=-4), x=112, y=GROUND)
    return sc


@typechecked
def _slip(*, ctx: Ctx, focus: bool) -> Scene:
    """The cash machine prints its slip (the receipt of a withdrawal)."""
    sc, st = _scene(
        ctx=ctx,
        sid="receipt",
        caption="The cash machine prints a slip, and she keeps it.",
        layers=("receipt_img",),
        focus=focus,
        blob="ice",
        lines="sky",
    )
    st.put(svg=a.rect(x=250, y=36, w=170, h=182, r=4, fill="cream", seed=7))
    st.put(svg=a.cash_machine(), x=335, y=GROUND - 8)
    st.move(
        svg=_paper(ctx=ctx, h=70, image=ctx.receipt_image),
        x=335,
        y=GROUND - 80,
        keys=[
            (0, {"sy": 0.05, "o": 0}),
            (0.15, {"sy": 0.05, "o": 1}),
            (1.2, {"sy": 1.0}),
            (1.5, {"x": 0, "y": 0}),
            (2.2, {"x": -180, "y": -40, "r": -8}),
            (3.4, {"x": -180, "y": -40, "r": -8}),
        ],
        origin="50% 0%",
    )
    st.put(svg=a.grandma(sweater="clay"), x=128, y=GROUND)
    st.put(
        svg=a.arm(x0=14, y0=-84, x1=30, y1=-100, sleeve="clay", bend=-4),
        x=128,
        y=GROUND,
    )
    return sc


# --- at home -----------------------------------------------------------------
@typechecked
def photo(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="photo",
        caption="At home she takes a photo of the receipt with her phone.",
        layers=("receipt_img",),
        focus=focus,
        blob="mauve",
        lines="plum",
    )
    st.put(
        svg=a.rect(x=60, y=GROUND - 12, w=360, h=14, r=4, fill="salmon", seed=9)
    )
    st.put(
        svg=_paper(ctx=ctx, h=86, image=ctx.receipt_image),
        x=240,
        y=GROUND - 104,
        s=1.0,
    )
    shot = (
        a.picture(ref=ctx.receipt_image, x=-14, y=-26, w=28, h=52)
        if ctx.receipt_image
        else a.rect(
            x=-12, y=-24, w=24, h=48, r=2, fill="white", seed=None, width=1.6
        )
    )
    st.move(
        svg=a.phone(),
        x=240,
        y=64,
        keys=[
            (0, {"y": -8}),
            (1.0, {"y": 0}),
            (2.6, {"y": 0}),
            (3.2, {"y": -6}),
        ],
    )
    st.move(svg=shot, x=240, y=64, keys=_pop(t=1.45))
    st.move(
        svg=a.flash(),
        x=258,
        y=38,
        keys=[
            (0, {"s": 0, "o": 0}),
            (1.2, {"s": 0, "o": 0}),
            (1.35, {"s": 1.3, "o": 1}),
            (1.7, {"s": 0.2, "o": 0}),
        ],
    )
    for side in (-1, 1):
        st.put(
            svg=a.arm(
                x0=side * 70,
                y0=40,
                x1=side * 22,
                y1=8,
                sleeve="sage",
                bend=side * 8,
            ),
            x=240,
            y=64,
        )
    return sc


@typechecked
def upload(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="upload",
        caption=(
            "The photo goes into the program's receipt folder. "
            "It has no answers yet."
        ),
        layers=("receipt_lbl_before",),
        focus=focus,
        blob="ice",
        lines="sky",
    )
    st.put(
        svg=a.phone(
            screen=(
                a.picture(ref=ctx.receipt_image, x=-14, y=-26, w=28, h=52)
                if ctx.receipt_image
                else ""
            )
        ),
        x=110,
        y=120,
    )
    st.put(svg=a.laptop(), x=348, y=GROUND)
    st.put(svg=a.folder(), x=348, y=GROUND - 22, s=0.9)
    pic = (
        a.picture(ref=ctx.receipt_image, x=-12, y=-22, w=24, h=44)
        if ctx.receipt_image
        else _paper(ctx=ctx, h=40)
    )
    st.move(
        svg=a.rect(
            x=-14, y=-24, w=28, h=48, r=3, fill="white", seed=None, width=2
        )
        + pic,
        x=110,
        y=120,
        keys=[
            (0, {"o": 0}),
            (0.3, {"o": 1, "x": 0, "y": 0, "r": 0}),
            (1.0, {"x": 120, "y": -50, "r": 10}),
            (1.7, {"x": 238, "y": 40, "r": 0, "s": 0.7}),
            (1.9, {"o": 0}),
        ],
    )
    st.move(
        svg=a.bubble(w=30, h=26) + a.text(x=15, y=19, s="?", size=17),
        x=372,
        y=96,
        keys=_pop(t=2.0),
    )
    return sc


@typechecked
def questions(*, ctx: Ctx, focus: bool) -> Scene:
    qs = ctx.questions or [
        ("date", "When did you buy this?"),
        ("amount", "How much did you pay?"),
        ("category", "What did you spend it on?"),
    ]
    sc, st = _scene(
        ctx=ctx,
        sid="questions",
        caption=(
            "The program asks a few questions about the receipt. "
            "She types the answers."
        ),
        layers=("receipt_lbl_tui",),
        focus=focus,
        blob="butter",
        lines="salmon",
    )
    sc.design = 4.6
    sc.duration = 4.6 if focus else 3.2
    step = (sc.design - 0.4) / len(qs[:3])
    paper_h, paper_x, paper_y = 142.0, 84.0, 44.0
    st.put(
        svg=_paper(ctx=ctx, h=paper_h, image=ctx.receipt_image),
        x=paper_x,
        y=paper_y,
    )
    st.put(svg=a.laptop(), x=352, y=GROUND, s=1.3)
    for k, (qid, q) in enumerate(qs[:3]):
        t0 = 0.2 + k * step
        shown = [
            (0, {"o": 0}),
            (t0, {"o": 0}),
            (t0 + 0.2, {"o": 1}),
            (t0 + step - 0.15, {"o": 1}),
            (t0 + step, {"o": 0}),
        ]
        lines = _wrap(s=q, width=19)
        body = "".join(
            a.text(x=0, y=k2 * 16, s=ln, size=13.5)
            for k2, ln in enumerate(lines)
        )
        st.move(svg=body, x=352, y=GROUND - 92, keys=shown)
        st.move(
            svg=a.rect(
                x=-44, y=0, w=88, h=9, r=4.5, fill="sun", seed=None, width=1.5
            ),
            x=352,
            y=GROUND - 36,
            keys=[
                (0, {"sx": 0, "o": 0}),
                (t0 + 0.4, {"sx": 0, "o": 1}),
                (t0 + step - 0.2, {"sx": 1.0, "o": 1}),
                (t0 + step, {"o": 0}),
            ],
            origin="0% 50%",
        )
        box = _receipt_box(ctx=ctx, qid=qid, paper_h=paper_h)
        if box:
            bx, by, bw, bh = box
            st.move(
                svg=(
                    f'<rect x="{bx - 2:.1f}" y="{by - 2:.1f}"'
                    f' width="{bw + 4:.1f}" height="{bh + 4:.1f}" rx="3"'
                    f' fill="{c(name="sun")}" opacity="0.55" stroke="{INK}"'
                    ' stroke-width="1.4"/>'
                ),
                x=paper_x,
                y=paper_y,
                keys=shown,
            )
    st.put(
        svg=a.grandma(sweater="mauve", left_arm=False),
        x=196,
        y=GROUND + 4,
        s=0.9,
    )
    st.move(
        svg=a.arm(x0=14, y0=-84, x1=62, y1=-70, sleeve="mauve", bend=6),
        x=196,
        y=GROUND + 4,
        s=0.9,
        keys=[
            (0, {"r": 0}),
            (0.3, {"r": -4}),
            (0.6, {"r": 0}),
            (0.9, {"r": -4}),
            (1.2, {"r": 0}),
            (1.5, {"r": -4}),
            (1.8, {"r": 0}),
            (2.1, {"r": -4}),
            (2.4, {"r": 0}),
            (2.7, {"r": -4}),
            (3.0, {"r": 0}),
        ],
        origin="0% 50%",
    )
    return sc


@typechecked
def _receipt_box(
    *, ctx: Ctx, qid: str, paper_h: float
) -> tuple[float, float, float, float] | None:
    """Where question *qid* is printed on the receipt drawn with height
    *paper_h* (origin at its top middle), from the receipt's real boxes."""
    boxes = ctx.receipt_boxes.get(qid)
    img_w, img_h = ctx.receipt_size
    if not boxes or not img_w or not ctx.receipt_image:
        return None
    w = round(paper_h * img_w / img_h, 1)
    scale = min((w - 3) / img_w, (paper_h - 3) / img_h)
    left = -w / 2 + 1.5 + ((w - 3) - img_w * scale) / 2
    x0 = min(b["x"] for b in boxes)
    y0 = min(b["y"] for b in boxes)
    x1 = max(b["x"] + b["w"] for b in boxes)
    y1 = max(b["y"] + b["h"] for b in boxes)
    return (
        left + x0 * scale,
        1.5 + y0 * scale,
        (x1 - x0) * scale,
        (y1 - y0) * scale,
    )


@typechecked
def _paper(*, ctx: Ctx, h: float, image: str = "") -> str:
    """Receipt paper at the real receipt's proportions."""
    img_w, img_h = ctx.receipt_size
    aspect = img_w / img_h if img_w and img_h else 0.72
    return a.receipt_paper(h=h, image=image, aspect=aspect)


@typechecked
def _wrap(*, s: str, width: int) -> list[str]:
    from .render import wrap_caption

    return wrap_caption(s=s, width=width)[:3]


@typechecked
def answers(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="answers",
        caption="Her answers are saved next to the photo.",
        layers=("receipt_lbl_after",),
        focus=focus,
        blob="sage",
        lines="green",
    )
    st.put(
        svg=_paper(ctx=ctx, h=110, image=ctx.receipt_image),
        x=170,
        y=40,
        s=1.15,
    )
    card_body = a.rect(x=0, y=0, w=150, h=96, r=6, fill="white", seed=11)
    rows = ctx.answers or ["", "", ""]
    for k, row in enumerate(rows[:3]):
        if row:
            card_body += a.text(
                x=12, y=26 + k * 26, s=row[:24], size=11.5, anchor="start"
            )
        else:
            card_body += a.line(
                x1=12, y1=22 + k * 26, x2=120, y2=22 + k * 26, width=2.4
            )
    st.move(
        svg=card_body,
        x=250,
        y=70,
        keys=[
            (0, {"x": 120, "o": 0}),
            (0.3, {"x": 120, "o": 0}),
            (1.0, {"x": 0, "o": 1}),
        ],
    )
    st.move(svg=a.check(size=20), x=392, y=72, keys=_pop(t=1.4))
    return sc


@typechecked
def match(*, ctx: Ctx, focus: bool) -> Scene:
    layers = ("matching_cfg", "matching_out")
    if ctx.match == "cash":
        sc, st = _scene(
            ctx=ctx,
            sid="match",
            caption=(
                "She paid with cash, so there is no bank payment to look for."
            ),
            layers=layers,
            focus=focus,
            blob="ice",
            lines="teal",
        )
        st.put(
            svg=_paper(ctx=ctx, h=100, image=ctx.receipt_image),
            x=150,
            y=50,
            s=1.1,
        )
        st.move(svg=a.wallet(), x=330, y=120, s=1.8, keys=_pop(t=0.4))
        st.move(svg=a.check(size=20), x=380, y=80, keys=_pop(t=1.2))
        return sc
    caption = {
        "wider": (
            "No bank payment fits at first, so the program looks a few "
            "days further and finds it."
        ),
        "choose": (
            "Several bank payments look alike, so she picks the right one."
        ),
    }.get(
        ctx.match,
        "The program finds the bank payment that belongs to this receipt.",
    )
    sc, st = _scene(
        ctx=ctx,
        sid="match",
        caption=caption,
        layers=layers,
        focus=focus,
        blob="ice",
        lines="teal",
    )
    st.put(
        svg=_paper(ctx=ctx, h=100, image=ctx.receipt_image), x=120, y=46, s=1.1
    )
    rows = ctx.statement_row.split("\n") if ctx.statement_row else []
    st.put(
        svg=a.statement(rows=5, hot_row=2, hot_text=rows[0] if rows else ""),
        x=350,
        y=40,
        s=1.2,
    )
    if ctx.match == "wider":
        st.move(
            svg=a.rect(
                x=-60,
                y=-10,
                w=120,
                h=20,
                r=8,
                fill="none",
                seed=None,
                width=2.6,
            ),
            x=350,
            y=104,
            keys=[
                (0, {"sy": 0.6, "o": 1}),
                (0.6, {"sy": 0.6}),
                (1.6, {"sy": 2.6}),
            ],
        )
    path_d = "M146,110 C220,110 250,74 296,74"
    st.move(
        svg=(
            f'<path d="{path_d}" fill="none" stroke="{INK}" stroke-width="3.2"'
            ' stroke-linecap="round" stroke-dasharray="8 7"/>'
        ),
        keys=[(0, {"o": 0}), (1.0, {"o": 0}), (1.3, {"o": 1})],
    )
    st.move(svg=a.check(size=20), x=420, y=60, keys=_pop(t=1.8))
    return sc


@typechecked
def book(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="book",
        caption="Everything is written into her money book.",
        layers=("journal_out",),
        focus=focus,
        blob="mauve",
        lines="plum",
    )
    st.put(svg=a.book(lines_shown=0), x=240, y=GROUND - 6, s=1.7)
    for k in range(3):
        y = GROUND - 6 + (-48 + k * 11) * 1.7
        st.move(
            svg=a.line(x1=0, y1=0, x2=56, y2=-6, width=3),
            x=240 - 78,
            y=y + 3,
            keys=[
                (0, {"sx": 0}),
                (0.3 + k * 0.5, {"sx": 0}),
                (0.7 + k * 0.5, {"sx": 1}),
            ],
            origin="0% 50%",
        )
        st.move(
            svg=a.line(x1=0, y1=-6, x2=54, y2=0, colour="#5e81ac", width=3),
            x=240 + 22,
            y=y,
            keys=[
                (0, {"sx": 0}),
                (0.45 + k * 0.5, {"sx": 0}),
                (0.85 + k * 0.5, {"sx": 1}),
            ],
            origin="0% 50%",
        )
    if ctx.journal_line:
        st.move(
            svg=a.text(x=0, y=0, s=ctx.journal_line, size=15),
            x=240,
            y=56,
            keys=_pop(t=1.6),
        )
    return sc


@typechecked
def overview(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="overview",
        caption="She sees where her money goes.",
        layers=("visualization",),
        focus=focus,
        blob="butter",
        lines="salmon",
    )
    st.move(svg=a.pie(r=48), x=180, y=110, keys=_pop(t=0.3))
    st.move(
        svg=a.bars(),
        x=280,
        y=GROUND - 30,
        s=1.4,
        keys=[(0, {"sy": 0}), (0.6, {"sy": 0}), (1.4, {"sy": 1})],
        origin="0% 100%",
    )
    st.put(svg=a.grandma(), x=420, y=GROUND, s=0.8)
    st.put(
        svg=a.arm(x0=-14, y0=-84, x1=-40, y1=-104, bend=4),
        x=420,
        y=GROUND,
        s=0.8,
    )
    return sc


# --- whole-program steps -----------------------------------------------------
@typechecked
def crop(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="crop",
        caption="She turns and crops the photo so the receipt is straight.",
        layers=("receipt_img",),
        focus=focus,
        blob="ice",
        lines="sky",
    )
    st.move(
        svg=_paper(ctx=ctx, h=110),
        x=240,
        y=50,
        s=1.1,
        keys=[(0, {"r": 14}), (0.6, {"r": 14}), (1.6, {"r": 0})],
        origin="50% 50%",
    )
    for dx, dy, rot in (
        (-44, 40, 0),
        (44, 40, 90),
        (44, 176, 180),
        (-44, 176, 270),
    ):
        st.move(
            svg=(
                f'<path d="M0,14 L0,0 L14,0" fill="none" stroke="{INK}"'
                ' stroke-width="4" stroke-linecap="round"/>'
            ),
            x=240 + dx,
            y=dy,
            keys=_pop(t=1.8),
        )
        st.scene.parts[-1] = st.scene.parts[-1].replace(
            '"><g class', f' rotate({rot})"><g class', 1
        )
    return sc


@typechecked
def run(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="run",
        caption="She starts the program, and it does the sorting for her.",
        layers=("journal_out",),
        focus=focus,
        blob="sage",
        lines="green",
    )
    screen = a.circle(
        cx=0, cy=-47, r=18, fill="green", seed=None, width=2.6
    ) + a.text(x=0, y=-42, s="go", size=13)
    st.put(svg=a.laptop(screen=screen), x=170, y=GROUND)
    st.move(
        svg=a.gear(r=22), x=330, y=110, keys=[(0, {"r": 0}), (3.0, {"r": 180})]
    )
    st.move(
        svg=a.gear(r=14, fill="sun"),
        x=362,
        y=140,
        keys=[(0, {"r": 0}), (3.0, {"r": -260})],
    )
    st.move(svg=a.book(lines_shown=3), x=400, y=GROUND, s=0.6, keys=_pop(t=1.6))
    return sc


@typechecked
def classify(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="classify",
        caption=(
            "Bank payments without a receipt are sorted into her boxes too."
        ),
        layers=("csv_txn",),
        focus=focus,
        blob="butter",
        lines="salmon",
    )
    st.put(svg=a.statement(rows=4, hot_row=-1), x=120, y=40, s=1.15)
    names = ctx.categories or ["groceries", "food", "income"]
    for k, name in enumerate(names[:3]):
        st.put(
            svg=a.jar(label=name, fill=["sage", "butter", "ice"][k]),
            x=290 + k * 66,
            y=GROUND,
        )
        st.move(
            svg=(
                '<rect x="-26" y="-4" width="52" height="8" rx="4"'
                f' fill="#8fbcbb" stroke="{INK}" stroke-width="1.5"/>'
            ),
            x=120,
            y=66 + k * 15,
            keys=[
                (0, {"x": 0, "y": 0, "o": 1}),
                (0.4 + k * 0.6, {"x": 0, "y": 0}),
                (
                    1.1 + k * 0.6,
                    {"x": 170 + k * 66, "y": 110 - k * 15, "s": 0.6},
                ),
                (1.25 + k * 0.6, {"o": 0}),
            ],
        )
    return sc


@typechecked
def safe(*, ctx: Ctx, focus: bool) -> Scene:
    sc, st = _scene(
        ctx=ctx,
        sid="safe",
        caption="Everything stays on her own computer at home.",
        layers=(),
        focus=focus,
        blob="ice",
        lines="teal",
    )
    st.put(svg=a.house(), x=200, y=GROUND, s=1.5)
    st.move(svg=a.lock(), x=330, y=150, s=1.6, keys=_pop(t=0.8))
    return sc


BUILDERS: dict[str, Callable[..., Scene]] = {
    "setup": setup,
    "categories": categories,
    "opening": opening,
    "pay": pay,
    "cash_machine": cash_machine,
    "statement": statement,
    "receipt": receipt,
    "photo": photo,
    "upload": upload,
    "questions": questions,
    "answers": answers,
    "match": match,
    "book": book,
    "overview": overview,
    "crop": crop,
    "run": run,
    "classify": classify,
    "safe": safe,
}
