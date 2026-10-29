"""The story site speaks plain words.

The story YAML is written for developers; the site is read by people who have
never kept accounts.  ``user_stories/dag/plain_words.py`` rewrites every text
the site shows.  These tests pin the agreed phrases and scan a freshly built
site for the words it must not show any more (story numbers, TUI, CSV, DAG,
layer, the "Segment" view name) and for the keyboard-shortcut hints.
"""

import json
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DAG_DIR = REPO_ROOT / "user_stories" / "dag"
if str(DAG_DIR) not in sys.path:
    sys.path.insert(0, str(DAG_DIR))

from plain_words import find_jargon, plain  # noqa: E402

DOUBLED = re.compile(r"\b(\w+(?: \w+)?) \1\b", re.IGNORECASE)


class _VisibleText(HTMLParser):
    """Text a reader sees: everything outside <script>/<style>, including
    the page title and SVG tooltips."""

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.texts: list[str] = []

    def handle_starttag(self, tag, attrs) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag) -> None:
        if tag in ("script", "style"):
            self._skip -= 1

    def handle_data(self, data) -> None:
        if not self._skip and data.strip():
            self.texts.append(" ".join(data.split()))


def _story_texts() -> list[str]:
    data = yaml.safe_load(
        (DAG_DIR / "userstory_dag_data.yaml").read_text(encoding="utf-8")
    )
    texts: list[str] = []
    for story in data["stories"]:
        for key in ("title", "as_a", "i_want", "so_that", "no_dag_reason"):
            if isinstance(story.get(key), str):
                texts.append(story[key])
        texts += [str(a) for a in story.get("acceptance_criteria") or []]
    for layer in data["layers"]:
        texts.append(layer["label"])
        for node in layer["nodes"]:
            texts += [node["label"], node.get("desc", "")]
            texts += [c["label"] for c in node.get("components") or []]
    return texts


@pytest.mark.parametrize(
    "developer,plain_text",
    [
        ("the bank CSV", "the statement file from your bank's website"),
        (
            "label a receipt in the TUI",
            "answer a few questions about a receipt",
        ),
        (
            "match the receipt to a CSV transaction",
            "find the bank payment that belongs to this receipt",
        ),
    ],
)
def test_agreed_phrases(developer, plain_text) -> None:
    assert plain(text=developer) == plain_text


def test_rewrite_is_idempotent_and_never_doubles_words() -> None:
    for text in _story_texts():
        once = plain(text=text)
        assert plain(text=once) == once, text
        if DOUBLED.search(once) and not DOUBLED.search(text):
            pytest.fail(f"{text!r} became {once!r}")


@pytest.fixture(scope="module")
def built_site(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("site")
    subprocess.run(
        [
            sys.executable,
            "generate_site.py",
            "--output",
            str(out),
            # reference videos by URL instead of copying them (faster)
            "--media-base-url",
            "https://media.invalid",
        ],
        cwd=DAG_DIR,
        check=True,
        capture_output=True,
    )
    return out


def _pages(site: Path) -> list[Path]:
    return [site / "index.html"] + sorted((site / "stories").glob("*.html"))


def _shown(page: Path) -> list[str]:
    html = page.read_text(encoding="utf-8")
    parser = _VisibleText()
    parser.feed(html)
    shown = list(parser.texts)
    for name in ("CAPTIONS", "LAYER_LABELS"):
        m = re.search(rf"const {name} = (\{{.*?\}});", html)
        if m:
            shown += list(json.loads(m.group(1)).values())
    return shown


def test_site_shows_no_jargon(built_site) -> None:
    offenders = []
    for page in _pages(built_site):
        for text in _shown(page):
            found = find_jargon(text=text)
            if found:
                offenders.append(f"{page.name}: {found} in {text[:100]!r}")
    assert not offenders, "\n".join(offenders[:20])


def test_site_has_no_keyboard_shortcut_hints(built_site) -> None:
    for page in _pages(built_site):
        html = page.read_text(encoding="utf-8")
        assert "<kbd" not in html, page.name
        assert 'class="nav-hints"' not in html, page.name


def test_receipt_stories_explain_each_question(built_site) -> None:
    """Every TUI question in a story's video has a plain caption."""
    page = (built_site / "stories" / "US-2b.3.html").read_text(encoding="utf-8")
    timestamps = json.loads(
        re.search(r"const TIMESTAMPS = (\{.*?\});", page).group(1)
    )
    captions = json.loads(
        re.search(r"const CAPTIONS = (\{.*?\});", page).group(1)
    )
    asked = {
        k.split("__")[1]
        for k in timestamps
        if k.startswith("tui_") and "__" in k
    }
    assert asked and asked <= set(captions)
    assert (
        captions["exchange_rate"] == "How many pounds did you get for one euro?"
    )
