"""Guards for the terminal sessions (``scenarios/sessions/``).

A session is one real run of the real program in a real shell; its golden
run record, the DAG texts, the story pages and the demo video all come from
that run.  The always-on tests here read committed files only (no TUI, no
ffmpeg) and fail when any of them drift apart:

* every session has a golden run record whose facts are what the manifest
  expects;
* the video's sidecar carries the fingerprint of that same run (a code
  change that alters the run turns this red until
  ``gifs/scripts/record_session.sh <session>`` is re-run);
* every step and every DAG node the manifest names has a marker in the
  sidecar, so no caption or highlight has an invented time;
* every node a session names exists in the DAG data, in the layer its
  binding says; every story of the session points at the session's video,
  starts at a marker that exists and shows only nodes the recording marks;
* every step has a caption, in plain words.

The slow test at the end is the local golden check: a fresh real run must
reproduce the golden.  It is skipped in CI like the labelling scenarios'
real runs (see test_scenarios.py).
"""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DAG_DIR = REPO_ROOT / "user_stories" / "dag"
if str(DAG_DIR) not in sys.path:
    sys.path.insert(0, str(DAG_DIR))

from plain_words import find_jargon, plain  # noqa: E402
from story_components import get_story_by_id, load_dag_data  # noqa: E402

from scenarios.harness.session import (  # noqa: E402
    all_sessions,
    check_expectations,
    load_golden,
    step_captions,
)

SESSIONS = {session.id: session for session in all_sessions()}
IDS = sorted(SESSIONS)


def _golden(session) -> dict:
    golden = load_golden(session)
    assert golden is not None, (
        f"{session.id}: no golden run record — run "
        f"`UPDATE_GOLDEN=1 gifs/scripts/record_session.sh {session.id}`"
    )
    return golden


def _sidecar(session) -> dict:
    path = session.sidecar_path
    assert path.exists(), (
        f"{path.relative_to(REPO_ROOT)} missing — record it with "
        f"`gifs/scripts/record_session.sh {session.id}`"
    )
    return json.loads(path.read_text())


def _named_nodes(session) -> list[str]:
    """Every DAG node the manifest emits a marker for."""
    nodes: list[str] = []

    def add(value) -> None:
        if value is None:
            return
        for node in value if isinstance(value, list) else [value]:
            if node not in nodes:
                nodes.append(str(node))

    for step in session.steps:
        add(step.get("node"))
        for action in step.get("screen") or []:
            add(action.get("node"))
    return nodes


def _layers() -> dict[str, str]:
    return {
        node["id"]: layer["name"]
        for layer in load_dag_data()["layers"]
        for node in layer["nodes"]
    }


def test_there_are_sessions() -> None:
    assert IDS, "no session manifests under scenarios/sessions/"


@pytest.mark.parametrize("session_id", IDS)
def test_golden_facts_are_what_the_manifest_expects(session_id) -> None:
    session = SESSIONS[session_id]
    golden = _golden(session)
    assert session.expect, f"{session_id}: the manifest expects nothing"
    assert check_expectations(session, golden) == []
    assert [step["id"] for step in golden["steps"]] == [
        str(step["id"]) for step in session.steps
    ]


@pytest.mark.parametrize("session_id", IDS)
def test_recorded_run_is_the_golden_run(session_id) -> None:
    session = SESSIONS[session_id]
    sidecar, golden = _sidecar(session), _golden(session)
    assert sidecar.get("run_fingerprint") == golden.get("fingerprint"), (
        f"{session_id}: the recorded run ({sidecar.get('run_fingerprint')}) "
        f"is not the golden run ({golden.get('fingerprint')}); re-record so "
        "video, tests and diagram agree"
    )


@pytest.mark.parametrize("session_id", IDS)
def test_every_step_and_node_has_a_marker(session_id) -> None:
    session = SESSIONS[session_id]
    markers = _sidecar(session)["markers"]
    missing = [
        f"step__{step['id']}"
        for step in session.steps
        if f"step__{step['id']}" not in markers
    ]
    missing += [node for node in _named_nodes(session) if node not in markers]
    assert (
        not missing
    ), f"{session_id}: no marker in the recording for {missing}"
    times = [markers[f"step__{step['id']}"] for step in session.steps]
    assert times == sorted(times), f"{session_id}: steps out of order"


@pytest.mark.parametrize("session_id", IDS)
def test_nodes_exist_in_the_dag_data(session_id) -> None:
    session = SESSIONS[session_id]
    layers = _layers()
    unknown = [node for node in _named_nodes(session) if node not in layers]
    assert (
        not unknown
    ), f"{session_id}: nodes not in userstory_dag_data.yaml: {unknown}"
    for node, binding in (session.dag.get("node_bindings") or {}).items():
        assert node in layers, f"{session_id}: bound node {node} is unknown"
        assert layers[node] == binding.get("layer"), (
            f"{session_id}: {node} is in layer {layers[node]!r}, its binding "
            f"says {binding.get('layer')!r}"
        )
        assert node in _named_nodes(
            session
        ), f"{session_id}: {node} is bound but never shown in a step"
        lines = str(binding.get("label", "")).split("\n")
        assert len(lines) <= 2, f"{session_id}: label of {node} is too long"


@pytest.mark.parametrize("session_id", IDS)
def test_stories_show_the_session(session_id) -> None:
    session = SESSIONS[session_id]
    markers = _sidecar(session)["markers"]
    data = load_dag_data()
    assert session.stories, f"{session_id}: the manifest names no story"
    for story_id in session.stories:
        story = get_story_by_id(data=data, story_id=story_id)
        assert story is not None, f"{story_id} not in userstory_dag_data.yaml"
        assert story.get("gif_video") == session.gif_video, (
            f"{story_id}: gif_video {story.get('gif_video')!r} is not the "
            f"session's video {session.gif_video!r}"
        )
        start = story.get("video_start")
        assert (
            start is None or start in markers
        ), f"{story_id}: video_start {start!r} is not a marker of the recording"
        shown = [
            node
            for path in story.get("demo_paths") or story.get("paths") or []
            for node in path
        ]
        missing = sorted({node for node in shown if node not in markers})
        assert (
            not missing
        ), f"{story_id}: demo path nodes the recording never marks: {missing}"


@pytest.mark.parametrize("session_id", IDS)
def test_every_step_has_a_plain_caption(session_id) -> None:
    session = SESSIONS[session_id]
    captions = step_captions(session)
    without = [
        str(step["id"]) for step in session.steps if step["id"] not in captions
    ]
    assert not without, f"{session_id}: steps without a caption: {without}"
    for step_id, caption in captions.items():
        jargon = find_jargon(text=plain(text=caption))
        assert (
            not jargon
        ), f"{session_id}/{step_id}: caption is not plain words: {jargon}"


def test_every_recorded_story_names_a_real_video() -> None:
    """A story's ``gif_video`` that looks like a session video must be one
    (catches a typo that would silently show "no demo recorded")."""
    videos = {session.gif_video for session in SESSIONS.values()}
    claimed = {
        story["gif_video"]: story["id"]
        for story in load_dag_data()["stories"]
        if story.get("video_start")
    }
    unknown = {
        video: story for video, story in claimed.items() if video not in videos
    }
    assert not unknown, f"stories with video_start but no session: {unknown}"


def test_manifests_declare_only_known_keys() -> None:
    known = {
        "id",
        "title",
        "stories",
        "gif_video",
        "demo_dir",
        "terminal",
        "hooks",
        "tui_node",
        "root",
        "env",
        "steps",
        "expect",
        "dag",
    }
    for session in SESSIONS.values():
        data = yaml.safe_load(session.path.read_text())
        assert (
            set(data) <= known
        ), f"{session.id}: unknown keys {sorted(set(data) - known)}"


# ---------------------------------------------------------------------------
# The real run (slow, local): a fresh run reproduces the golden.
# ---------------------------------------------------------------------------
_missing = []
if not shutil.which("hledger"):
    _missing.append("hledger (not on PATH)")
try:
    import pexpect  # noqa: F401
    import pyte  # noqa: F401
except Exception:
    _missing.append("pexpect/pyte")
try:
    import tui_labeller  # noqa: F401
except Exception:
    _missing.append("tui_labeller (tui-image-labeller not installed)")


@pytest.mark.slow
@pytest.mark.skipif(
    bool(_missing), reason=f"session prerequisites missing: {_missing}"
)
@pytest.mark.skipif(
    bool(os.environ.get("CI"))
    and not os.environ.get("SCENARIO_FORCE_REAL_RUN"),
    reason=(
        "real pty-driven run is the local golden check; CI enforces "
        "no-drift through the always-on tests above"
    ),
)
@pytest.mark.parametrize("session_id", IDS)
def test_real_run_matches_golden(session_id, tmp_path) -> None:
    from scenarios.harness.session import run

    session = SESSIONS[session_id]
    record = run(session, base=tmp_path / "session")
    golden = _golden(session)
    assert check_expectations(session, record) == []
    assert record["facts"] == golden["facts"]
    assert record["steps"] == golden["steps"]
