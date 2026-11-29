"""The routes ("flows") through the stories.

``user_stories/dag/user_flows.yaml`` lists, per situation a person may be in,
the steps they take and the story behind each step.  These tests keep that
file true: every story exists, every command is one the program accepts
(checked with the program's own argument parser), every clip starts at a
marker its recording has.  They also check the built site: one page per
route, linked from the landing page, the top bar and the stories on it.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DAG_DIR = REPO_ROOT / "user_stories" / "dag"
GIFS_DIR = REPO_ROOT / "gifs"
if str(DAG_DIR) not in sys.path:
    sys.path.insert(0, str(DAG_DIR))

from flows import (  # noqa: E402
    clip_bounds,
    flow_problems,
    load_flows,
    program_invocations,
    step_kind,
)

FLOW_IDS = [
    "start-from-nothing",
    "every-month",
    "teach-the-ai",
    "look-back",
    "new-laptop",
    "second-person",
]


def _stories() -> dict[str, dict]:
    data = yaml.safe_load(
        (DAG_DIR / "userstory_dag_data.yaml").read_text(encoding="utf-8")
    )
    return {story["id"]: story for story in data["stories"]}


def _has_page(story: dict) -> bool:
    """The site writes a page for a story with a path or a stated reason
    for having none (generate_site.dag_stories)."""
    return bool(story.get("paths") or story.get("no_dag_reason"))


def _sidecar(story: dict) -> dict | None:
    """The markers of the story's recording; None when there is none."""
    stem = story.get("gif_video")
    if not stem:
        return None
    found = sorted(GIFS_DIR.glob(f"*/output/{stem}_markers.json"))
    if not found:
        return None
    return json.loads(found[0].read_text(encoding="utf-8")).get("markers", {})


def _steps(flows: list[dict]) -> list[tuple[str, dict]]:
    return [
        (f"{flow['id']} step {n}", step)
        for flow in flows
        for n, step in enumerate(flow["steps"], start=1)
    ]


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------
def test_the_six_routes_are_there() -> None:
    flows = load_flows()
    assert [flow["id"] for flow in flows] == FLOW_IDS
    for flow in flows:
        kinds = [step_kind(step=step) for step in flow["steps"]]
        assert len(kinds) >= 5, flow["id"]
        assert "program" in kinds, flow["id"]


def test_a_broken_file_is_refused() -> None:
    good = {
        "id": "a-route",
        "title": "A route",
        "who": "Somebody",
        "goal": "Somewhere",
        "colour": "#123abc",
        "steps": [{"title": "One", "what": "The first step."}],
    }
    assert flow_problems(data={"flows": [good]}) == []
    broken = [
        ({**good, "colour": "blue"}, "colour"),
        ({**good, "id": "A Route"}, "id"),
        ({**good, "steps": []}, "steps"),
        ({**good, "extra": 1}, "extra"),
        ({**good, "steps": [{"title": "One"}]}, "what"),
        (
            {**good, "steps": [{**good["steps"][0], "video_from": "x"}]},
            "video_from",
        ),
        (
            {**good, "steps": [{**good["steps"][0], "cmd": "ls"}]},
            "'cmd'",
        ),
        (
            {
                **good,
                "steps": [
                    {**good["steps"][0], "outside": True, "by": "program"}
                ],
            },
            "contradict",
        ),
    ]
    for flow, word in broken:
        problems = flow_problems(data={"flows": [flow]})
        assert problems and any(word in p for p in problems), (word, problems)
    assert flow_problems(data={"flows": [good, good]})  # the same id twice


def test_who_does_a_step() -> None:
    step = {"title": "t", "what": "w"}
    assert step_kind(step=step) == "you"
    assert step_kind(step={**step, "outside": True}) == "outside"
    assert (
        step_kind(step={**step, "command": "hledger_preprocessor --backup"})
        == "program"
    )
    assert step_kind(step={**step, "command": "git clone x"}) == "you"
    assert step_kind(step={**step, "by": "program"}) == "program"


def test_route_text_is_in_plain_words() -> None:
    """Routes are read by people who never kept accounts: no story numbers,
    no key names, none of the words the site does not show; and the plain
    rewrite leaves the text as it is written."""
    from plain_words import find_jargon, plain

    keys = re.compile(r"\b(?:Alt|Ctrl|Shift)\+|\b(?:Enter|Esc|Tab)\b")
    for flow in load_flows():
        texts = [flow["title"], flow["who"], flow["goal"]]
        for step in flow["steps"]:
            texts += [step["title"], step["what"]]
        for text in texts:
            assert not find_jargon(text=text), text
            assert not keys.search(text), text
            assert plain(text=text) == text, text


def test_every_step_story_has_a_page() -> None:
    stories = _stories()
    missing = [
        f"{where}: {step['story']}"
        for where, step in _steps(load_flows())
        if step.get("story") and not _has_page(stories.get(step["story"], {}))
    ]
    assert not missing, "no story page for:\n" + "\n".join(missing)


def test_every_command_is_one_the_program_accepts() -> None:
    """The flags of every ``hledger_preprocessor`` line exist, with the
    values they need: the program's own parser reads the line."""
    from hledger_config.arg_parser import (
        assert_args_are_valid,
        create_arg_parser,
    )

    parser = create_arg_parser()
    known = set(parser._option_string_actions)
    lines = program_invocations(
        flows=load_flows(), program="hledger_preprocessor"
    )
    assert len(lines) >= 20
    for where, arguments in lines:
        for token in arguments:
            if token.startswith("-"):
                assert token.split("=", 1)[0] in known, (where, token)
        try:
            args = parser.parse_args(arguments)
        except SystemExit:
            pytest.fail(f"{where}: the program refuses {arguments}")
        assert_args_are_valid(args=args)


def test_every_ai_command_is_one_hledger_ai_accepts() -> None:
    lines = program_invocations(
        flows=load_flows(), program="python -m hledger_ai"
    )
    assert lines
    # In its own process: this test setup replaces scikit-learn by a mock.
    listed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json; from hledger_ai.cli import build_parser;"
                "print(json.dumps(sorted("
                "build_parser()._option_string_actions)))"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if listed.returncode != 0:
        pytest.skip("hledger-ai is not installed")
    known = set(json.loads(listed.stdout.strip().splitlines()[-1]))
    for where, arguments in lines:
        for token in arguments:
            if token.startswith("-"):
                assert token.split("=", 1)[0] in known, (where, token)


def test_clips_start_at_markers_their_recordings_have() -> None:
    """A step's ``video_from``/``video_to`` is a marker of its story's
    recording.  Checked for every recording that has its sidecar; a session
    that is not recorded yet has none, and is checked once it is."""
    stories = _stories()
    wrong = []
    for where, step in _steps(load_flows()):
        markers = _sidecar(stories.get(step.get("story", ""), {}))
        if markers is None:
            continue
        for key in ("video_from", "video_to"):
            if step.get(key) and step[key] not in markers:
                wrong.append(f"{where}: {step['story']} has no {step[key]}")
    assert not wrong, "\n".join(wrong)


def test_a_clip_is_one_step_of_the_recording() -> None:
    markers = {"step__a": 1.0, "some_node": 2.5, "step__b": 5.0}
    assert clip_bounds(
        markers=markers, video_from="step__a", video_to=None
    ) == (1.0, 5.0)
    assert clip_bounds(
        markers=markers, video_from="step__b", video_to=None
    ) == (5.0, None)
    assert clip_bounds(
        markers=markers, video_from="some_node", video_to=None
    ) == (2.5, None)
    assert clip_bounds(
        markers=markers, video_from="some_node", video_to="step__b"
    ) == (2.5, 5.0)
    assert clip_bounds(
        markers=markers, video_from="step__gone", video_to=None
    ) == (None, None)
    assert clip_bounds(markers=markers, video_from=None, video_to=None) == (
        None,
        None,
    )


# ---------------------------------------------------------------------------
# The built site
# ---------------------------------------------------------------------------
def _page(site: Path, relative: str) -> str:
    return (site / relative).read_text(encoding="utf-8")


def test_every_route_has_a_page_linked_from_the_landing_page(
    built_site,
) -> None:
    index = _page(built_site, "index.html")
    assert "Pick a route" in index
    assert "double-entry bookkeeping" in index
    assert "only on your own computer" in index
    for flow in load_flows():
        assert (built_site / "flows" / f"{flow['id']}.html").is_file()
        # the card and the top bar
        assert index.count(f'href="flows/{flow["id"]}.html"') == 2, flow["id"]


def test_a_route_page_shows_every_step_in_order(built_site) -> None:
    stories = _stories()
    flows = load_flows()
    for flow in flows:
        page = _page(built_site, f"flows/{flow['id']}.html")
        assert 'href="../index.html"' in page
        for other in flows:  # the top bar, on every route page
            assert f'href="./{other["id"]}.html"' in page, other["id"]
        steps = flow["steps"]
        # one stop in the picture and one card per step, in order
        assert page.count('class="route-stop ') == len(steps), flow["id"]
        anchors = re.findall(
            r'<li class="flow-step [^"]*" id="step-(\d+)"', page
        )
        assert anchors == [str(n) for n in range(1, len(steps) + 1)]
        for n, step in enumerate(steps, start=1):
            assert f'href="#step-{n}"' in page
            kind = step_kind(step=step)
            assert f'<li class="flow-step kind-{kind}" id="step-{n}"' in page
            if step.get("story") and _has_page(stories.get(step["story"], {})):
                assert f'href="../stories/{step["story"]}.html"' in page
        for line in [
            line
            for step in steps
            for line in str(step.get("command", "")).splitlines()
            if line.strip()
        ]:
            assert line.strip() in page.replace("&amp;", "&"), line


def test_stories_link_back_to_their_routes(built_site) -> None:
    stories = _stories()
    checked = 0
    for flow in load_flows():
        for step in flow["steps"]:
            story = stories.get(step.get("story", ""), {})
            if not _has_page(story):
                continue
            page = _page(built_site, f"stories/{story['id']}.html")
            line = re.search(r'<div class="story-routes">(.*?)</div>', page)
            assert line, story["id"]
            assert f'href="../flows/{flow["id"]}.html"' in line.group(1)
            # the top bar of a story page lists the routes too
            assert page.count(f'href="../flows/{flow["id"]}.html"') == 2
            checked += 1
    assert checked >= 10
    # a story on no route has no such line
    on_a_route = {
        step.get("story") for flow in load_flows() for step in flow["steps"]
    }
    other = next(
        sid
        for sid, story in stories.items()
        if _has_page(story) and sid not in on_a_route
    )
    assert 'class="story-routes"' not in _page(
        built_site, f"stories/{other}.html"
    )


def test_clips_wait_for_the_viewer_and_start_at_their_step(
    built_site,
) -> None:
    videos = 0
    for flow in load_flows():
        page = _page(built_site, f"flows/{flow['id']}.html")
        for tag in re.findall(r"<video[^>]*>", page):
            assert 'preload="none"' in tag, tag
            assert "autoplay" not in tag, tag
            videos += 1
        # Stills of the clips are made from recordings on this disk only;
        # this site was built with the recordings hosted elsewhere.
        assert "poster=" not in page
    assert videos >= 5

    # One clip checked against its recording's own markers.
    stories = _stories()
    flow = next(f for f in load_flows() if f["id"] == "start-from-nothing")
    step = next(s for s in flow["steps"] if s.get("story") == "US-2b.1")
    markers = _sidecar(stories["US-2b.1"])
    if markers is None:
        pytest.skip("US-2b.1 has no recording sidecar")
    start = markers[step["video_from"]]
    page = _page(built_site, "flows/start-from-nothing.html")
    assert f'data-from="{start:.2f}"' in page
    assert f"#t={start:.2f}" in page


def test_the_routes_are_a_thin_bar_on_top_and_there_is_no_side_pane(
    built_site,
) -> None:
    """Every page has the bar of routes on top, the route being read is
    marked in it, and no page has the old pane of stories on the left."""
    flows = load_flows()
    pages = ["index.html", "stories/US-2b.1.html"] + [
        f"flows/{flow['id']}.html" for flow in flows
    ]
    for relative in pages:
        page = _page(built_site, relative)
        assert '<nav class="topbar"' in page, relative
        assert 'class="sidebar' not in page, relative
        assert page.count('class="topbar-dot"') == len(flows), relative
    for flow in flows:
        page = _page(built_site, f"flows/{flow['id']}.html")
        marked = re.findall(
            r'<a href="\./([a-z-]+)\.html" class="active"', page
        )
        assert marked == [flow["id"]], flow["id"]
        assert page.count('aria-current="page"') == 1
    # a story page marks the routes it is a step of
    story = _page(built_site, "stories/US-B.3.html")
    assert re.search(r'new-laptop\.html" class="related"', story)
    # every story stays reachable: the list under the picture
    index = _page(built_site, "index.html")
    assert '<details class="story-index">' in index
    assert index.count('data-story="') == len(
        [s for s in _stories().values() if _has_page(s)]
    )


def test_steps_about_a_receipt_show_that_receipt(built_site) -> None:
    """The steps that answer or put aside a receipt show its picture
    between the text and the recording."""
    page = _page(built_site, "flows/every-month.html")
    cards = re.findall(
        r'<li class="flow-step [^"]*" id="step-(\d+)">(.*?)</li>', page, re.S
    )
    with_receipt = {
        number: re.search(r'src="\.\./assets/receipts/([^"]+)"', card).group(1)
        for number, card in cards
        if "flow-step-receipt" in card
    }
    assert with_receipt == {
        "3": "ekoplaza_card_stained.png",
        "4": "coffee_cash.png",
    }
    for name in with_receipt.values():
        assert (built_site / "assets" / "receipts" / name).is_file()
    titles = dict(
        re.findall(
            r'id="step-(\d+)">.*?<h2 class="flow-step-title">(.*?)</h2>',
            page,
            re.S,
        )
    )
    assert titles["3"].startswith("Correct what the AI filled in")
    assert "Confirm" not in " ".join(titles.values())


def test_the_little_car_drives_in_the_last_step_of_the_first_route(
    built_site,
) -> None:
    """A joke at the bottom of step 12 of "Starting from nothing" and
    nowhere else (route_car.py); its pictures are in the site."""
    page = _page(built_site, "flows/start-from-nothing.html")
    cards = dict(
        re.findall(
            r'<li class="flow-step [^"]*" id="step-(\d+)">(.*?)</li>',
            page,
            re.S,
        )
    )
    with_car = [n for n, card in cards.items() if 'class="route-car"' in card]
    assert with_car == ["12"]
    car = cards["12"]
    # the car comes last in the card and has no caption
    assert car.rstrip().endswith("</figure>\n</div>")
    assert "rc-caption" not in car
    assert car.count("drake-wheel.png") == 2  # both wheels
    for name in ("drake-wheel.png", "drake-head.png", "fifty-head.png"):
        assert f'href="../assets/route_car/{name}"' in car
        assert (built_site / "assets" / "route_car" / name).is_file()
    css = _page(built_site, "assets/css/style.css")
    assert "@keyframes rc-drive" in css
    assert "prefers-reduced-motion: reduce" in css
    for flow in load_flows():
        if flow["id"] != "start-from-nothing":
            other = _page(built_site, f"flows/{flow['id']}.html")
            assert 'class="route-car"' not in other, flow["id"]


def test_the_back_seat_takes_any_picture_by_relative_path(tmp_path) -> None:
    """``BACK_SEAT_IMAGE`` (a path relative to ``route_car/``) puts that
    picture on the back seat instead of the drawn puppet; a missing file
    warns and keeps the puppet (route_car.py)."""
    from route_car import ART_DIR, copy_route_car_art, route_car_html

    warnings: list[str] = []
    stand_in = "fifty-head.png"  # any picture in route_car/ will do
    html = route_car_html(back_seat=stand_in, warn=warnings.append)
    assert 'href="../assets/route_car/back-seat.png"' in html
    assert "rc-puppet" not in html
    copied = copy_route_car_art(
        output_dir=tmp_path, back_seat=stand_in, warn=warnings.append
    )
    published = tmp_path / "assets" / "route_car" / "back-seat.png"
    assert published.read_bytes() == (ART_DIR / stand_in).read_bytes()
    assert copied == 4
    # a path into a sub folder works the same
    sub = ART_DIR.parent / "route_car"
    assert (
        route_car_html(back_seat=f"../{sub.name}/{stand_in}").count(
            "back-seat.png"
        )
        == 1
    )
    assert warnings == []

    for broken in ("no-such-picture.png", "../route_car.py"):
        html = route_car_html(back_seat=broken, warn=warnings.append)
        assert "rc-puppet" in html and "back-seat" not in html
    assert len(warnings) == 2
    assert "rc-puppet" in route_car_html(back_seat=None)


def test_the_back_seat_sits_still_unless_asked_and_the_plate_reads() -> None:
    """``BACK_SEAT_WOBBLE`` (default False) keeps the back-seat rider
    still, a puppet or a picture; the plate shows ``PLATE_TEXT`` and turns
    back when the car drives left (route_car.py)."""
    from route_car import (
        BACK_SEAT_WOBBLE,
        PLATE_TEXT,
        route_car_css,
        route_car_html,
    )

    assert BACK_SEAT_WOBBLE is False
    assert PLATE_TEXT == "NOW WE HERE"
    puppet = route_car_html(back_seat=None)
    assert "rc-puppet rc-still" in puppet
    picture = route_car_html(back_seat="fifty-head.png")
    assert "rc-back-seat-picture rc-still" in picture
    for wobbling in (
        route_car_html(back_seat=None, back_seat_wobble=True),
        route_car_html(back_seat="fifty-head.png", back_seat_wobble=True),
    ):
        assert "rc-still" not in wobbling
    assert f">{PLATE_TEXT}</text>" in puppet
    assert ">ANOTHER<" in route_car_html(back_seat=None, plate="ANOTHER")
    css = route_car_css()
    assert ".rc-rider.rc-still { animation: none; }" in css
    assert "@keyframes rc-unflip" in css
    # it leaves on the left: pushed out by its own width
    assert "translateX(-100%) scaleX(-1)" in css
