"""Every story page shows a short animation of what the story means.

The animation (user_stories/dag/animation) is built from the story's own
steps and, for scenario stories, from the plain values of the real run.
These tests keep it short, plain-worded, in pipeline order, and honest:
every amount or date it draws must come from the story's run or its own
DAG node labels.
"""

import html
import json
import re
import sys
import xml.etree.ElementTree as ET  # nosec B405: parses SVG made by this test
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DAG_DIR = REPO_ROOT / "user_stories" / "dag"
for p in (REPO_ROOT, DAG_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import generate_site as gs  # noqa: E402
from animation.storyboard import MAX_SCENES, MAX_SECONDS, ORDER  # noqa: E402
from plain_words import find_jargon  # noqa: E402

from scenarios.harness.display import (  # noqa: E402
    captions_for_run,
    display_facts,
    money,
)
from scenarios.harness.manifest import all_manifests  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"
TOKEN = re.compile(r"[€£$]\d+(?:[.,]\d+)?|\d{4}-\d{2}-\d{2}|-?\d+\.\d{2}\b")
MANIFESTS = {m.id: m for m in all_manifests()}


@pytest.fixture(scope="module")
def site():
    raw = gs.load_data()
    data = gs.plain_site_data(data=raw)
    node_index = gs.build_node_index(data=data)
    gs.plain_node_index(
        node_index=node_index, say=gs.make_plain_say(stories=raw["stories"])
    )
    return gs.dag_stories(stories=data["stories"]), node_index


def _captions(story_id: str) -> dict:
    """Captions of the questions the story's recording asked."""
    manifest = MANIFESTS.get(story_id)
    if not manifest or not manifest.data.get("recording"):
        return {}
    recording = manifest.data["recording"]
    demo = recording["demo_dir"]
    sidecar = REPO_ROOT / "gifs" / demo / "output" / f"{demo}_markers.json"
    markers = json.loads(sidecar.read_text())["markers"]
    prefix = recording["tui_node"] + "__"
    asked = [
        k[len(prefix) :]
        for k in sorted(markers, key=markers.get)
        if k.startswith(prefix)
    ]
    return captions_for_run(
        facts=gs.scenario_facts(story_id=story_id), question_ids=asked
    )


def _animation(story: dict, node_index: dict) -> str:
    receipt = story.get("receipt_image")
    if receipt and not (gs.RECEIPTS_ROOT / receipt).exists():
        receipt = None
    return gs.story_animation_svg(
        story=story,
        node_index=node_index,
        captions=_captions(story["id"]),
        receipt_image=receipt,
    )


def _root(svg: str) -> ET.Element:
    """Parse an animation this test just generated (trusted input)."""
    return ET.fromstring(svg)  # nosec B314


def _scenes(svg: str) -> list:
    root = _root(svg)
    return json.loads(html.unescape(root.attrib["data-scenes"]))


def _texts(svg: str) -> list:
    root = _root(svg)
    return [
        "".join(el.itertext())
        for el in root.iter()
        if el.tag in (f"{SVG}text", f"{SVG}title", f"{SVG}desc")
    ]


def test_every_story_has_a_short_animation_in_pipeline_order(site) -> None:
    stories, node_index = site
    for story in stories:
        svg = _animation(story, node_index)
        scenes = _scenes(svg)
        assert 1 <= len(scenes) <= MAX_SCENES, story["id"]
        duration = float(_root(svg).attrib["data-duration"])
        assert duration <= MAX_SECONDS + 0.01, (story["id"], duration)
        ids = [s["id"] for s in scenes]
        assert ids == sorted(ids, key=ORDER.index), (story["id"], ids)


def test_animation_text_is_plain(site) -> None:
    stories, node_index = site
    for story in stories:
        for text in _texts(_animation(story, node_index)):
            assert not find_jargon(text=text), (story["id"], text)


def test_every_drawn_number_comes_from_the_story(site) -> None:
    """No invented prices or dates: amounts and dates in the drawings come
    from the story's real run (scenario stories) or its own node labels."""
    stories, node_index = site
    for story in stories:
        allowed = set()
        facts = gs.scenario_facts(story_id=story["id"])
        if facts:
            values = {**facts, **display_facts(facts=facts)}
            for value in values.values():
                allowed |= set(TOKEN.findall(str(value)))
        for path in story.get("paths") or []:
            for node_id in path:
                info = node_index.get(node_id, {})
                for key in ("label", "desc"):
                    text = str(info.get(key, ""))
                    allowed |= set(TOKEN.findall(text))
                    # "1000 EUR" in a label may be drawn as "€1000"
                    for amount, code in re.findall(
                        r"(\d+(?:\.\d+)?) ([A-Z]{3})", text
                    ):
                        allowed.add(money(amount=float(amount), currency=code))
        for text in _texts(_animation(story, node_index)):
            for token in TOKEN.findall(text):
                assert token in allowed, (story["id"], token, text)


@pytest.mark.parametrize(
    "story_id,amounts",
    [
        ("US-2b.1", ["€42.17"]),
        ("US-2b.2", ["€20", "€15"]),
        ("US-2b.3", ["£100", "€117.50"]),
        ("US-2b.4", ["€50", "€30", "€20"]),
        ("US-2b.5", ["€75", "€25"]),
    ],
)
def test_scenario_stories_show_their_real_amounts(
    site, story_id, amounts
) -> None:
    stories, node_index = site
    story = next(s for s in stories if s["id"] == story_id)
    shown = " ".join(_texts(_animation(story, node_index)))
    for amount in amounts:
        assert amount in shown, (story_id, amount)
    scenes = {s["id"]: s for s in _scenes(_animation(story, node_index))}
    assert scenes["questions"]["focus"], "the labelling step is this story"


def test_reduced_motion_shows_a_still_frame(site) -> None:
    stories, node_index = site
    svg = _animation(stories[0], node_index)
    assert "prefers-reduced-motion: reduce" in svg


def test_story_pages_show_the_animation_top_right(built_site) -> None:
    for page in sorted((built_site / "stories").glob("US-*.html")):
        markup = page.read_text(encoding="utf-8")
        header = markup.split('<div class="story-header"', 1)[1]
        assert (
            header.lstrip()
            .split(">", 1)[1]
            .lstrip()
            .startswith('<figure class="story-anim-box">')
        ), page.name
        story_id = page.stem
        assert (
            built_site / "assets" / "animations" / f"{story_id}.svg"
        ).exists()
