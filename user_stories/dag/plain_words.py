"""Plain words for the story site.

The user stories are written for developers ("label a receipt in the TUI",
"bank CSV", "DAG layers").  The site is also read by people who have never
kept accounts, so every text taken from the story data goes through
``plain()`` before it is shown.  The agreed replacements are:

    bank CSV                                -> the statement file from your
                                               bank's website
    label a receipt in the TUI              -> answer a few questions about a
                                               receipt
    match the receipt to a CSV transaction  -> find the bank payment that
                                               belongs to this receipt

The other rules are grammatical variants of those, plus the words the site no
longer shows: DAG, layer, segment and story numbers (``US-2b.1`` becomes the
story's title).  ``JARGON`` is what may not appear in the built site;
``test/site/test_plain_words.py`` scans every generated page for it, so new
story text cannot bring it back unnoticed.

The story YAML keeps the developer wording; only the rendered site changes.
"""

from __future__ import annotations

import re
from typing import Callable, Union

from typeguard import typechecked

Replacement = Union[str, Callable[[re.Match], str]]


@typechecked
def _ing(*, match: re.Match, base: str, ing: str) -> str:
    """Pick the -ing form when the matched verb had one."""
    return ing if match.group(1) else base


# Ordered: specific phrases first, the bare words last.
RULES: list[tuple[str, Replacement]] = [
    # --- The agreed phrases ---------------------------------------------------
    (
        r"\bmatch(ing)? (?:the|a|this) receipt to (?:a|the) CSV transaction\b",
        lambda m: _ing(
            match=m,
            base="find the bank payment that belongs to this receipt",
            ing="finding the bank payment that belongs to this receipt",
        ),
    ),
    (
        r"\b[Ll]abel(ling)? a receipt in the TUI\b",
        lambda m: _ing(
            match=m,
            base="answer a few questions about a receipt",
            ing="answering a few questions about a receipt",
        ),
    ),
    # --- Bank payments and statements (CSV) -----------------------------------
    (r"\bCSV-to-CSV transactions\b", "transfers between your own accounts"),
    (r"\breceipt-to-CSV\b", "receipt-to-bank-payment"),
    (r"\bCSV-to-CSV\b", "account-to-account"),
    (r"\bstatement CSVs\b", "statement files"),  # "bank statement CSV file"
    (r"\bstatement CSV\b", "statement"),
    (r"\bReceipt-to-CSV Transaction Matching\b", "Find the bank payment"),
    (r"\b[Bb]ank CSV Transactions\b", "Bank payments"),
    (r"\b(?:bank )?CSV transactions\b", "bank payments"),
    (r"\b(?:bank )?CSV transaction\b", "bank payment"),
    (r"\b(?:bank )?CSV rows\b", "lines on the bank statement"),
    (r"\b(?:bank )?CSV row\b", "line on the bank statement"),
    (r"\bthe bank CSV\b", "the statement file from your bank's website"),
    (r"\ba bank CSV\b", "a statement file from your bank's website"),
    (r"\bbank CSVs\b", "statement files from your bank's website"),
    (  # "my EUR bank CSV" -> "my EUR bank statement"
        r"\b(my|your|our|their|his|her|its|no|each|every|any|this|that|same)"
        r"((?: [A-Z]{3})?) bank CSV\b",
        r"\1\2 bank statement",
    ),
    (r"\bBank CSV\b", "Bank statement"),
    (r"\bbank CSV\b", "bank statement"),
    (r"\((\w+) CSV\)", r"(\1 statement)"),  # short node labels: "(EUR CSV)"
    (r"\bCSVs\b", "bank statements"),
    (r"\bCSV\b", "bank statement"),
    # --- Receipt questions (the TUI) ------------------------------------------
    (r"\bLabel receipt in TUI\b", "Answer questions"),  # a step name
    (r"(?m)^TUI label\b", "Answer questions"),  # node labels
    (r"\bthe TUI label is\b", "the answers are"),
    (r"\bTUI label\b", "receipt answers"),
    (
        r"\bLabel (.+?) receipt via TUI based on image\b",
        r"Answer questions about the \1 receipt, looking at its photo",
    ),
    (r"\bLabel (.+?) via TUI\b", r"Answer questions about the \1"),
    (r"\bafter TUI labelling\b", "after answering the receipt questions"),
    (r"\bTUI labell(?:ing|er)\b", "receipt questions"),
    (r"\blabelling TUI\b", "receipt question screen"),
    (r"\bno TUI needed\b", "no questions needed"),
    (r"\bwithout any TUI interaction\b", "without asking you anything"),
    (r"\bTUI (?=[A-Z]{2})", ""),  # outcome labels such as "TUI WIDEN DATE"
    (
        r"\b(?:in|via|using|from) (?:the )?TUI\b",
        "on the receipt question screen",
    ),
    (r"\bthe TUI\b", "the receipt question screen"),
    (r"\bTUI\b", "receipt question screen"),
    # --- Words the site no longer shows ---------------------------------------
    (r"\bNo DAG diagram:", "No diagram for this story:"),
    (r"\b(?:the )?(?:main |transaction )?DAG (?:layers|nodes)\b", "the steps"),
    (r"\bDAG path\b", "path"),
    (r"\bDAG\b", "diagram"),
    (r"\blayers\b", "steps"),
    (r"\blayer\b", "step"),
]
_COMPILED = [(re.compile(p), r) for p, r in RULES]

# Story numbers: US-2b.1 (a story), US-3.x / US-2b (a whole step), optionally
# followed by "(matching) stories", which the replacement already says.  The
# sections without a step number have letters: US-C.6, US-AI.1, US-T.2, US-B.3,
# US-X.1.
STORY_REF_RE = re.compile(
    r"\bUS-(\d+[a-zA-Z]?|[A-Z]{1,2})(?:\.(\d+|x))?\b((?: \w+)? stories\b)?"
)

# What must not appear in visible site text (see the module docstring).
JARGON: dict[str, str] = {
    "story number": r"\bUS-[\dA-Z]",
    "TUI": r"\bTUI\b",
    "CSV": r"\bCSVs?\b",
    "DAG": r"\bDAG\b",
    "layer": r"\b[Ll]ayers?\b",
    "segment (as a view name)": r"\bSegment\b",
}


@typechecked
def plain(*, text: str) -> str:
    """Rewrite one developer text in plain words (idempotent)."""
    for pattern, replacement in _COMPILED:
        text = pattern.sub(replacement, text)
    return text


@typechecked
def replace_story_refs(
    *,
    text: str,
    titles: dict[str, str],
    step_names: dict[str, str],
) -> str:
    """``US-2b.1`` -> the story's title in quotes; ``US-3.x``/``US-2b`` -> the
    step's name.  Unknown numbers become "another story"."""

    return STORY_REF_RE.sub(
        lambda m: _story_ref(match=m, titles=titles, step_names=step_names),
        text,
    )


@typechecked
def _story_ref(
    *, match: re.Match, titles: dict[str, str], step_names: dict[str, str]
) -> str:
    """Replacement text for one story-number match (see replace_story_refs)."""
    step, number = match.group(1), match.group(2)
    tail = match.group(3) or ""
    if number and number != "x":
        title = titles.get(f"US-{step}.{number}")
        quoted = f"\u201c{title}\u201d" if title else "another story"
        return quoted + tail
    name = step_names.get(step)
    return f"the \u201c{name}\u201d stories" if name else "other stories"


@typechecked
def find_jargon(*, text: str) -> list[str]:
    """Names of the ``JARGON`` entries found in *text*."""
    return [name for name, rx in JARGON.items() if re.search(rx, text)]
