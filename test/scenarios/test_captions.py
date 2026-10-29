"""Plain captions for every question the demo videos show.

While a story's video is on a TUI question, the page shows a plain caption
beside the highlighted receipt line.  These guards fail when the TUI asks a
question that has no caption (a new question in tui-image-labeller), when a
caption needs a value the run does not have, or when the scenario's typed
answer contradicts what the caption says the question means.
"""

import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scenarios.harness.display import (  # noqa: E402
    CAPTIONS_FILE,
    captions_for_run,
    load_captions,
)
from scenarios.harness.manifest import all_manifests  # noqa: E402

GIFS = REPO_ROOT / "gifs"
MANIFESTS = {m.id: m for m in all_manifests() if m.data.get("recording")}
IDS = sorted(MANIFESTS)
JARGON = re.compile(r"\b(TUI|CSV|JSON|DAG)\b")


def _asked(scenario_id: str) -> list[str]:
    """Question ids in the order the recording focused them."""
    recording = MANIFESTS[scenario_id].data["recording"]
    demo = recording["demo_dir"]
    sidecar = GIFS / demo / "output" / f"{demo}_markers.json"
    markers = json.loads(sidecar.read_text())["markers"]
    prefix = recording["tui_node"] + "__"
    keys = sorted(
        (k for k in markers if k.startswith(prefix)), key=markers.__getitem__
    )
    return [k[len(prefix) :] for k in keys]


def _facts(scenario_id: str) -> dict:
    record = json.loads(MANIFESTS[scenario_id].run_record_path.read_text())
    return record["facts"]


@pytest.mark.parametrize("scenario_id", IDS)
def test_every_recorded_question_has_a_caption(scenario_id) -> None:
    asked = _asked(scenario_id)
    assert asked, f"{scenario_id}: the recording focused no TUI question"
    captions = captions_for_run(facts=_facts(scenario_id), question_ids=asked)
    assert set(captions) == set(asked)
    for question_id, text in captions.items():
        assert text.strip(), question_id
        assert "{" not in text, (question_id, text)


def test_captions_avoid_jargon() -> None:
    data = load_captions()
    texts = list(data["captions"].values()) + list(data["withdrawal"].values())
    for text in texts:
        assert not JARGON.search(text), (CAPTIONS_FILE.name, text)


def test_exchange_rate_caption_matches_the_slip() -> None:
    """The caption names the currencies of the real withdrawal."""
    captions = captions_for_run(
        facts=_facts("US-2b.3"), question_ids=["exchange_rate"]
    )
    assert (
        captions["exchange_rate"] == "How many pounds did you get for one euro?"
    )


@pytest.mark.parametrize("scenario_id", IDS)
def test_typed_exchange_rate_follows_the_tui_convention(scenario_id) -> None:
    """The TUI asks "Exchange rate (1 source = X destination)", so the typed
    rate times the debited amount is the cash received.  (US-2b.3 once typed
    the inverse, 1.175, which the caption above would contradict.)"""
    script = MANIFESTS[scenario_id].script
    withdrawal = script.get("withdrawal") or {}
    if "exchange_rate" not in withdrawal:
        pytest.skip("not a foreign withdrawal")
    rate = float(withdrawal["exchange_rate"])
    debited = float(withdrawal["amount_debited"])
    received = float(script["change"])
    assert debited * rate == pytest.approx(received, rel=0.005), (
        f"{scenario_id}: {debited} x {rate} != {received}; the rate is "
        "destination money per one source unit"
    )
