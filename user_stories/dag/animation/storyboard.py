"""Pick and order the scenes of one story's animation.

The scenes follow the story's own steps: its DAG path layers, in pipeline
order (setup, categories, starting money, the shop, the bank statement,
the receipt, the photo, the questions, the saved answers, finding the bank
payment, the money book, the overview).  Stories without a path get the
scenes of their section.  Scenes of the story's own part (its
``segment_nodes``) are marked "this story" and last longer.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any, Sequence

from typeguard import typechecked

from . import scenes as sc
from .render import Scene, render

LAYER_SCENES: dict[str, tuple[str, ...]] = {
    "config_accounts": ("setup",),
    "config_dir_paths": ("setup",),
    "config_file_names": ("setup",),
    "config_categorisation": ("setup",),
    "config_matching_algo": ("setup",),
    "categories": ("categories",),
    "start_journal": ("opening",),
    "receipt_img": ("pay", "receipt", "photo"),
    "csv_txn": ("statement",),
    "receipt_lbl_before": ("upload",),
    "receipt_lbl_tui": ("questions",),
    "receipt_lbl_after": ("answers",),
    "matching_cfg": ("match",),
    "matching_out": ("match",),
    "journal_out": ("book",),
    "visualization": ("overview",),
    # Newer stages have no scene of their own yet: the nearest one.
    "tag_defs": ("categories",),
    "rules_tui": ("classify",),
    "cat_rules": ("classify",),
    "rule_check": ("classify",),
    "ai_history": ("answers",),
    "ai_models": ("questions",),
    "tags": ("book",),
    "backup": ("safe",),
    "backup_repo": ("safe",),
    "restore": ("safe",),
    "relink": ("photo",),
}
ORDER = (
    "setup categories opening pay cash_machine statement receipt photo crop "
    "upload questions answers classify match run book overview safe"
).split()
SECTION_SCENES: dict[str, tuple[str, ...]] = {
    "Step 1a": ("setup",),
    "Step 1b": ("categories",),
    "Step 2a": ("photo", "crop"),
    "Step 2b": ("photo", "upload", "questions"),
    "Step 3": ("statement", "match"),
    "Step 4": ("run", "book"),
    "Step 5": ("book", "overview"),
    "Transaction Classification": ("statement", "classify"),
    "Private AI": ("photo", "questions", "answers"),
    "Tags and Traceability": ("statement", "book", "overview"),
    "Backup and Restore": ("safe",),
    "Cross-cutting": ("safe",),
}
EXTRA_BY_SECTION: dict[str, tuple[str, ...]] = {
    "Step 2a": ("crop",),
    "Step 4": ("run",),
    "Transaction Classification": ("classify",),
}
QUESTION_ORDER = (
    "date",
    "withdrawal_amount",
    "amount",
    "exchange_rate",
    "category",
    "shop_name",
)


@typechecked
def _section_key(*, section: str) -> str:
    for key in SECTION_SCENES:
        if section.startswith(key):
            return key
    return ""


@typechecked
def _first_sentence(*, s: str) -> str:
    m = re.match(r"(.+?[?.])(\s|$)", s)
    return m.group(1) if m else s


@typechecked
def build_ctx(
    *,
    story: dict[str, Any],
    node_index: dict[str, dict[str, Any]],
    values: dict[str, Any],
    captions: dict[str, str],
    receipt_png: Path | None,
) -> sc.Ctx:
    """Everything the scenes may show about *story*.  *values* are the plain
    values of the story's real run ({} when it has none)."""
    path = [n for p in story.get("paths") or [] for n in p]
    uid = "sa-" + re.sub(r"[^A-Za-z0-9]", "_", story["id"])
    ids = " ".join(path)
    ctx = sc.Ctx(
        uid=uid,
        section=story.get("section", ""),
        facts={
            k: str(v)
            for k, v in values.items()
            if isinstance(v, (str, int, float))
        },
    )
    f = ctx.facts
    if "debited_money" in f or "atm" in ids:
        ctx.payment = "withdrawal"
    elif "returned_money" in f or "return" in ids:
        ctx.payment = "return"
    elif "paid_2" in f or "split" in ids:
        ctx.payment = "split"
    elif f.get("account_type") == "physical" or re.search(r"img_\w*cash", ids):
        ctx.payment = "cash"
    category = f.get("category", "") or ids
    for key, item in (
        ("coffee", "coffee"),
        ("restaurant", "dinner"),
        ("dinner", "dinner"),
        ("clothing", "clothes"),
        ("return", "clothes"),
        ("groceries", "groceries"),
        ("ekoplaza", "groceries"),
    ):
        if key in category:
            ctx.item = item
            break
    ctx.shop = f.get("shop_name", "")
    if receipt_png and receipt_png.exists():
        ctx.receipt_data = "data:image/png;base64," + base64.b64encode(
            receipt_png.read_bytes()
        ).decode("ascii")
        ctx.receipt_image = f"#{uid}-receipt"
        boxes_path = receipt_png.with_name(receipt_png.stem + "_boxes.json")
        if boxes_path.exists():
            import json

            boxes = json.loads(boxes_path.read_text())
            ctx.receipt_size = (
                int(boxes["image_width"]),
                int(boxes["image_height"]),
            )
            ctx.receipt_boxes = boxes["fields"]
    for nid in path:
        info = node_index.get(nid)
        if not info:
            continue
        label = " ".join(str(info["label"]).split("\n"))
        layer = info["layer"]
        if layer == "config_accounts" and len(ctx.accounts) < 3:
            label = re.sub(r"\s*\(.*?\)", "", label)
            if any(label == known for _kind, known in ctx.accounts):
                continue
            kind = (
                "wallet"
                if "wallet" in nid and "btc" not in nid
                else (
                    "coin"
                    if re.search(r"btc|kraken|bitvavo|gold|silver", nid)
                    else "card"
                )
            )
            ctx.accounts.append((kind, label))
        elif layer == "categories" and not ctx.categories:
            ctx.categories = [
                str(comp.get("label") or comp.get("id"))
                for comp in info.get("components") or []
            ][:4]
        elif layer == "start_journal" and not ctx.opening:
            from scenarios.harness.display import money

            m = re.search(r"(\d+(?:\.\d+)?) ([A-Z]{3})", label)
            ctx.opening = (
                money(amount=float(m.group(1)), currency=m.group(2))
                if m
                else ""
            )
        elif layer == "csv_txn" and not ctx.statement_row:
            ctx.statement_row = str(info["label"])
        elif layer == "journal_out" and not ctx.journal_line:
            ctx.journal_line = label
        elif layer == "matching_out":
            if "skip_cash" in nid:
                ctx.match = "cash"
            elif "widen" in nid:
                ctx.match = "wider"
            elif "disambiguate" in nid:
                ctx.match = "choose"
    asked = [q for q in QUESTION_ORDER if q in captions]
    ctx.questions = [(q, _first_sentence(s=captions[q])) for q in asked[:3]]
    if f:
        if "withdrawn_money" in f:
            ctx.answers = [
                f.get("date_words", ""),
                f"{f['withdrawn_money']} in cash",
                f.get("debited_money", "") + " from the bank",
            ]
        else:
            ctx.answers = [
                f.get("date_words", ""),
                " ".join(
                    x for x in (f.get("paid", ""), f.get("pay_method", "")) if x
                ),
                f.get("category_top", "") or f.get("shop_name", ""),
            ]
    return ctx


@typechecked
def scene_ids(
    *,
    story: dict[str, Any],
    node_index: dict[str, dict[str, Any]],
    payment: str,
) -> list[str]:
    """The story's scenes in pipeline order."""
    layers = [
        node_index[n]["layer"]
        for p in story.get("paths") or []
        for n in p
        if n in node_index
    ]
    section = _section_key(section=story.get("section", ""))
    wanted: list[str] = []
    for layer in layers:
        wanted += LAYER_SCENES.get(layer, ())
    if not wanted:
        wanted = list(SECTION_SCENES.get(section, ("safe",)))
    wanted += EXTRA_BY_SECTION.get(section, ())
    if payment == "withdrawal" and "pay" in wanted:
        wanted = ["cash_machine" if s == "pay" else s for s in wanted]
        wanted = [s for s in wanted if s != "receipt"] + ["receipt"]
    return [s for s in ORDER if s in wanted]


@typechecked
def focus_scenes(
    *,
    story: dict[str, Any],
    node_index: dict[str, dict[str, Any]],
    chosen: Sequence[str],
    payment: str,
) -> list[str]:
    """Scenes about the story's own part (its segment nodes)."""
    seg_layers = {
        node_index[n]["layer"]
        for n in story.get("segment_nodes") or []
        if n in node_index
    }
    focus: list[str] = []
    for layer in seg_layers:
        for s in LAYER_SCENES.get(layer, ()):
            s = (
                "cash_machine"
                if (s == "pay" and payment == "withdrawal")
                else s
            )
            if s in chosen:
                focus.append(s)
    if not story.get("paths"):
        focus = list(chosen)
    return focus


# A short cartoon: at most this many scenes and seconds.  Scenes are dropped
# in this order (side steps first) and the rest sped up evenly.
MAX_SCENES = 9
MAX_SECONDS = 30.0
MIN_SCENE_SECONDS = 2.2
DROP_ORDER = (
    "opening",
    "categories",
    "upload",
    "answers",
    "crop",
    "receipt",
    "classify",
    "photo",
    "statement",
)


@typechecked
def storyboard(
    *,
    ctx: sc.Ctx,
    story: dict[str, Any],
    node_index: dict[str, dict[str, Any]],
) -> list[Scene]:
    chosen = scene_ids(story=story, node_index=node_index, payment=ctx.payment)
    focus = set(
        focus_scenes(
            story=story,
            node_index=node_index,
            chosen=chosen,
            payment=ctx.payment,
        )
    )
    also: tuple[str, ...] = ()
    ready = [s for s in ("setup", "categories", "opening") if s in chosen]
    if "setup" in ready and len(ready) > 1 and not focus & set(ready):
        # Getting ready is context here: one short scene says it all.
        also = tuple(ready[1:])
        chosen = [s for s in chosen if s not in also]
    for keep_focus in (True, False):
        for name in DROP_ORDER:
            if len(chosen) <= MAX_SCENES:
                break
            if name in chosen and not (keep_focus and name in focus):
                chosen.remove(name)
    built = [
        (
            sc.setup(ctx=ctx, focus="setup" in focus, also=also)
            if s == "setup"
            else sc.BUILDERS[s](ctx=ctx, focus=s in focus)
        )
        for s in chosen
    ]
    if len(built) == 1:
        built[0].duration = 5.0  # a single scene loops; give it time
    total = sum(scene.duration for scene in built)
    if total > MAX_SECONDS:
        factor = MAX_SECONDS / total
        for scene in built:
            scene.duration = max(
                MIN_SCENE_SECONDS, round(scene.duration * factor, 2)
            )
    return built


@typechecked
def story_animation(
    *,
    story: dict[str, Any],
    node_index: dict[str, dict[str, Any]],
    values: dict[str, Any],
    captions: dict[str, str],
    receipt_png: Path | None,
) -> str:
    """The animated SVG for one story."""
    ctx = build_ctx(
        story=story,
        node_index=node_index,
        values=values,
        captions=captions,
        receipt_png=receipt_png,
    )
    scenes = storyboard(ctx=ctx, story=story, node_index=node_index)
    defs = ""
    if ctx.receipt_data:
        w, h = ctx.receipt_size or (300, 420)
        defs = (
            f'<symbol id="{ctx.uid}-receipt" viewBox="0 0 {w} {h}"'
            ' preserveAspectRatio="xMidYMin meet"><image'
            f' href="{ctx.receipt_data}" width="{w}" height="{h}"/></symbol>'
        )
    return render(
        uid=ctx.uid,
        title=f"How it works: {story.get('title', '')}",
        scenes=scenes,
        defs=defs,
    )
