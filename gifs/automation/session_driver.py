#!/usr/bin/env python3
"""Drive a terminal *session*: real commands in a real shell, real TUIs.

``scenarios/sessions/<slug>.yaml`` lists the steps; this module types each
command at the prompt of a real ``bash`` in a pty, waits for what the
manifest says must be on the screen, presses the keys it names and checks
that every command ends as declared.  Nothing is printed by the driver
itself except invisible markers (OSC strings, swallowed by terminals and by
agg, kept by asciinema):

* ``hp-step=<step id>``  a step starts (the site's caption timeline);
* ``hp-node=<node id>``  a DAG node is on screen;

so the recording shows the program's own output and nothing else.  The same
function runs headlessly for the golden run record
(``scenarios/harness/session.py``) and under asciinema for the video
(``gifs/scripts/record_session.sh``).

Step keys (all optional except ``id``)::

    - id: categorise          # also the caption id on the site
      node: [tui_rules]       # DAG node(s) shown from the start of the step
      caption: "..."          # plain words, shown beside the video
      say: "..."              # shown as a shell comment before the command
      run: "hledger_preprocessor --config config.yaml -q"
      tui: true               # show pressed keys in the bottom right corner
                              # (tui: top = in the top right corner)
      screen:                 # while the command runs
        - {see: "Voorbeeld Winkel"}        # wait until it is on the screen
        - {gone: "Reading"}                # ... until it is not
        - {stream: "passphrase: "}         # ... until the output holds it
        - {focus: date}                    # ... until the labeller asks it
        - {type: "groceries:supermarket"}  # sent key by key
        - {key: enter}                     # a named key; {key: down, times: 2}
        - {secret: "the passphrase"}       # sent at once, never shown
        - {answers: US-2b.1, until: done}  # the labeller's questions, answered
                                           # as that scenario's script says,
                                           # up to (not including) `until`;
                                           # without `until`: to the end.
                                           # `first: date` when that question
                                           # has the focus already
        - {pause: 1.5}                     # let the viewer read
        - {node: rule_new}                 # a DAG node appears now
      expect: ["1 rule(s) added"]         # in this step's output
      exit: 0                 # the command's exit status (default 0)
      timeout: 300            # seconds for the prompt to come back
      after: 1.2              # pause after the step
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import pexpect

PROMPT_RE = re.compile(rb"\x1b\]9999;hp-prompt=(\d+)\x07")
FOCUS_RE = re.compile(rb"\x1b\]9999;hp-focus=([A-Za-z0-9_]+)\x07")
ANSI_RE = re.compile(
    rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*["
    rb" -/]*[@-~]|\x1b[()][0-9A-B]|\x1b[=>78]|\r"
)
ALT_SCREEN_RE = re.compile(rb"\x1b\[\?(?:1049|47|1047)[hl]")
# The exit status of the last command travels in the prompt, unseen.
PS1 = r"\[\e]9999;hp-prompt=$?\a\]\[\e[1;32m\]\W\[\e[0m\] \$ "
STEP_MARKER = "\x1b]9999;hp-step={id}\x07"
# "The driver now types the answer of <question>": markers.py checks it
# against the labeller's own focus markers.
DRIVER_MARKER = "\x1b]9999;hp-drv={id}\x07"
NODE_MARKER = "\x1b]9999;hp-node={id}\x07"

COMMAND_PACE = 0.035  # seconds per character typed at the prompt
TUI_PACE = 0.09  # seconds per character typed into a TUI
AFTER_STEP = 1.2
END_HOLD = 1.5

KEYS = {
    "enter": "\r",
    "tab": "\t",
    "shift+tab": "\x1b[Z",
    "esc": "\x1b",
    "space": " ",
    "backspace": "\x7f",
    "delete": "\x1b[3~",
    "up": "\x1b[A",
    "down": "\x1b[B",
    "right": "\x1b[C",
    "left": "\x1b[D",
    "home": "\x1b[H",
    "end": "\x1b[4~",
    "pgup": "\x1b[5~",
    "pgdn": "\x1b[6~",
    "shift+right": "\x1b[1;2C",
    "shift+left": "\x1b[1;2D",
    "alt+right": "\x1b[1;3C",
    "alt+left": "\x1b[1;3D",
    "alt+enter": "\x1b\r",
    "ctrl+up": "\x1b[1;5A",
    "ctrl+down": "\x1b[1;5B",
}
KEY_LABELS = {
    "\x1b[1;2C": "Shift+Right",
    "\x1b[1;2D": "Shift+Left",
    "\x1b[1;3C": "Alt+Right",
    "\x1b[1;3D": "Alt+Left",
    "\x1b\r": "Alt+Enter",
    "\x1b[1;5A": "Ctrl+Up",
    "\x1b[1;5B": "Ctrl+Down",
}


class SessionError(RuntimeError):
    """The session did not go as its manifest says."""


def key_bytes(name: str) -> str:
    """``enter``, ``alt+t``, ``ctrl+f``, ``q`` ... as the terminal sends it."""
    lowered = name.lower()
    if lowered in KEYS:
        return KEYS[lowered]
    if lowered.startswith("alt+") and len(name) == 5:
        return "\x1b" + name[4]
    if lowered.startswith("ctrl+") and len(name) == 6:
        return chr(ord(lowered[5]) - ord("a") + 1)
    if len(name) == 1:
        return name
    raise SessionError(f"unknown key {name!r}")


# The key corner is eight characters wide: longer names get a short form.
SHORT_LABELS = {
    "backspace": "Bksp",
    "delete": "Del",
    "shift+tab": "Sh+Tab",
    "shift+right": "Sh+Right",
    "shift+left": "Sh+Left",
    "alt+right": "Alt+Rgt",
    "alt+left": "Alt+Left",
    "alt+enter": "Alt+Entr",
    "ctrl+up": "Ctrl+Up",
    "ctrl+down": "Ctrl+Dn",
}


def key_label(name: str) -> str:
    """What the key corner shows for *name* (at most eight characters)."""
    lowered = name.lower()
    if lowered in SHORT_LABELS:
        return SHORT_LABELS[lowered]
    if lowered.startswith(("alt+", "ctrl+", "shift+")):
        mod, _, rest = name.partition("+")
        key = rest if len(rest) == 1 else rest.capitalize()
        label = f"{mod.capitalize()}+{key}"
    else:
        label = name.capitalize() if len(name) > 1 else name
    return label[:8]


class Terminal:
    """The pty of the session's shell, its screen and what it wrote."""

    def __init__(
        self, *, child: pexpect.spawn, rows: int, cols: int, relay: bool
    ) -> None:
        import pyte

        self.child = child
        self.rows, self.cols = rows, cols
        self.relay = relay
        self.stream = b""
        self.mark = 0  # everything before it was matched by a wait already
        self.config: Path | None = None  # the session's config.yaml
        self.screen = pyte.Screen(cols, rows)
        self._feed = pyte.ByteStream(self.screen)

    # -- output ------------------------------------------------------------
    def _take(self, data: bytes) -> None:
        if self.relay:
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        self.stream += data
        # pyte has one screen; a TUI entering or leaving the alternate
        # screen starts from an empty one, as a terminal does.
        position = 0
        for match in ALT_SCREEN_RE.finditer(data):
            self._feed.feed(data[position : match.start()])
            self.screen.reset()
            position = match.end()
        self._feed.feed(data[position:])

    def pump(self, seconds: float) -> None:
        """Relay the shell's output for *seconds* (never sleeps blind: each
        redraw lands in the recording when it happens)."""
        deadline = time.monotonic() + seconds
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            try:
                self._take(self.child.read_nonblocking(65536, timeout=left))
            except pexpect.TIMEOUT:
                return
            except pexpect.EOF:
                time.sleep(max(0.0, min(left, 0.05)))
                return

    def emit(self, marker: str) -> None:
        if self.relay:
            sys.stdout.buffer.write(marker.encode())
            sys.stdout.buffer.flush()

    # -- what is on screen ---------------------------------------------------
    def shown(self) -> str:
        return "\n".join(self.screen.display)

    def text_since(self, start: int) -> str:
        return ANSI_RE.sub(b"", self.stream[start:]).decode(
            "utf-8", errors="replace"
        )

    def wait(self, what: str, check: Any, *, timeout: float) -> Any:
        deadline = time.monotonic() + timeout
        while True:
            found = check()
            if found:
                return found
            if time.monotonic() > deadline:
                tail = self.text_since(max(self.mark, len(self.stream) - 3000))
                raise SessionError(
                    f"waited {timeout:.0f}s for {what}\n--- screen ---\n"
                    f"{self.shown()}\n--- last output ---\n{tail}"
                )
            if not self.child.isalive() and not self._pending():
                self.pump(0.2)
                if check():
                    return check()
                raise SessionError(
                    f"the shell ended while waiting for {what}\n"
                    f"{self.text_since(max(0, len(self.stream) - 3000))}"
                )
            self.pump(0.15)

    def _pending(self) -> bool:
        try:
            self._take(self.child.read_nonblocking(65536, timeout=0.05))
            return True
        except (pexpect.TIMEOUT, pexpect.EOF):
            return False

    def wait_stream(self, pattern: re.Pattern[bytes], *, timeout: float):
        def check():
            return pattern.search(self.stream, self.mark)

        match = self.wait(
            f"{pattern.pattern!r} in the output", check, timeout=timeout
        )
        self.mark = match.end()
        return match

    # -- input -------------------------------------------------------------
    def send(self, text: str) -> None:
        self.child.send(text)

    def type(self, text: str, *, pace: float, overlay: Any = None) -> None:
        for char in text:
            if overlay is not None:
                overlay.show_key(char)
            self.send(char)
            self.pump(pace)


def _overlay(*, rows: int, cols: int, relay: bool, where: Any) -> Any:
    """The corner that shows the pressed keys: bottom right, or top right
    when the TUI keeps its own line of keys at the bottom."""
    if not relay:
        return None
    from .key_display import KeyOverlay

    if str(where).lower() == "top":
        return KeyOverlay(rows=rows, cols=cols, padding_bottom=rows - 1)
    return KeyOverlay(rows=rows, cols=cols)


def _show(overlay: Any, label: str) -> None:
    """Draw *label* in the key corner (the overlay centres any text)."""
    if overlay is None:
        return
    from .key_display import KEY_NAMES

    KEY_NAMES.setdefault(label, label)
    overlay.show_key(label)


def _dump_screen(term: Terminal, name: str) -> None:
    """``SESSION_DEBUG_SCREENS=<folder>``: write the screen as text after
    every action, to see what a session looks like without recording it."""
    folder = os.environ.get("SESSION_DEBUG_SCREENS")
    if not folder:
        return
    Path(folder).mkdir(parents=True, exist_ok=True)
    count = len(list(Path(folder).glob("*.txt")))
    safe = re.sub(r"[^A-Za-z0-9_+-]+", "_", name)[:40]
    (Path(folder) / f"{count:03d}_{safe}.txt").write_text(term.shown() + "\n")


def _action(
    term: Terminal, action: dict[str, Any], *, overlay: Any, timeout: float
) -> None:
    try:
        _do_action(term, action, overlay=overlay, timeout=timeout)
    finally:
        _dump_screen(term, "_".join(f"{k}-{v}" for k, v in action.items()))


def _do_action(
    term: Terminal, action: dict[str, Any], *, overlay: Any, timeout: float
) -> None:
    for node in _as_list(action.get("node")):
        term.emit(NODE_MARKER.format(id=node))
    wait = float(action.get("timeout", timeout))
    if "see" in action:
        text = str(action["see"])
        term.wait(
            f"{text!r} on the screen",
            lambda: text in term.shown(),
            timeout=wait,
        )
    if "gone" in action:
        text = str(action["gone"])
        term.wait(
            f"{text!r} to leave the screen",
            lambda: text not in term.shown(),
            timeout=wait,
        )
    if "stream" in action:
        term.wait_stream(
            re.compile(re.escape(str(action["stream"]).encode())), timeout=wait
        )
    if "focus" in action:
        wanted = str(action["focus"]).encode()

        def focused():
            for match in FOCUS_RE.finditer(term.stream, term.mark):
                if match.group(1) == wanted:
                    return match
            return None

        match = term.wait(
            f"the question {wanted.decode()!r}", focused, timeout=wait
        )
        term.mark = match.end()
    if "answers" in action:
        _answer_questions(
            term,
            scenario=str(action["answers"]),
            until=action.get("until"),
            first=action.get("first"),
            overlay=overlay,
            timeout=wait,
        )
    if "type" in action:
        term.type(
            str(action["type"]),
            pace=float(action.get("pace", TUI_PACE)),
            overlay=overlay,
        )
    if "secret" in action:
        term.send(str(action["secret"]) + "\r")
        term.pump(0.3)
    if "key" in action:
        name = str(action["key"])
        for _ in range(int(action.get("times", 1))):
            _show(overlay, key_label(name))
            term.send(key_bytes(name))
            term.pump(float(action.get("pace", 0.35)))
    if "pause" in action:
        term.pump(float(action["pause"]))


def _answer_questions(
    term: Terminal,
    *,
    scenario: str,
    until: Any,
    first: Any,
    overlay: Any,
    timeout: float,
) -> None:
    """Answer the questions the labeller focuses, one after the other, as
    the labelling scenario *scenario* scripts them
    (``scenarios/harness/answers.py``), keyed in the way
    ``receipt_editor.FocusDriver`` does.  Stops when the question *until*
    gets the focus (it is left unanswered), else after ``done``.  *first*
    names the question that has the focus already (the labeller announces
    a question once, when it gets the focus)."""
    from scenarios.harness.answers import (
        KIND_DATE,
        KIND_DONE,
        KIND_FLOAT,
        KIND_HORIZONTAL,
        KIND_TEXT,
        KIND_VERTICAL,
        horizontal_option_index,
        to_answers,
    )
    from scenarios.harness.manifest import load_manifest

    assert term.config is not None  # nosec B101
    answers = to_answers(
        manifest=load_manifest(scenario), config_path=str(term.config)
    )
    pending = str(first) if first else None
    while True:
        if pending:
            question_id, pending = pending, None
        else:
            match = term.wait(
                "the labeller's next question",
                lambda: FOCUS_RE.search(term.stream, term.mark),
                timeout=timeout,
            )
            term.mark = match.end()
            question_id = match.group(1).decode()
        if until is not None and question_id == str(until):
            return
        if question_id not in answers:
            raise SessionError(
                f"the labeller asks {question_id!r}; scenario {scenario} "
                f"has no answer for it (known: {sorted(answers)})"
            )
        answer = answers[question_id]
        term.emit(DRIVER_MARKER.format(id=question_id))
        term.pump(0.5)
        if answer.kind == KIND_DATE:
            term.type(answer.value, pace=0.08, overlay=overlay)
            term.pump(0.5)
        elif answer.kind in (KIND_TEXT, KIND_FLOAT, KIND_VERTICAL):
            if answer.value:
                term.type(answer.value, pace=0.07, overlay=overlay)
                term.pump(0.5)
            _show(overlay, "Enter")
            term.send("\r")
            term.pump(0.3)
        elif answer.kind == KIND_HORIZONTAL:
            term.pump(0.6)
            if len(answer.value) == 1:
                _show(overlay, answer.value)
                term.send(answer.value)
            else:
                index = horizontal_option_index(
                    question_id=question_id, value=answer.value
                )
                for _ in range(index):
                    _show(overlay, "Right")
                    term.send(KEYS["right"])
                    term.pump(0.4)
                _show(overlay, "Enter")
                term.send("\r")
            term.pump(0.3)
        elif answer.kind == KIND_DONE:
            term.pump(0.4)
            _show(overlay, "Enter")
            term.send("\r")
            term.pump(0.3)
            return
        else:
            raise SessionError(f"unknown answer kind {answer.kind!r}")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def drive(ctx: Any, *, relay: bool) -> list[dict[str, Any]]:
    """Run every step of ``ctx.session`` in ``ctx.root``; returns the step
    results (``id``, ``exit`` and the step's ``output`` as text) and writes
    them to ``<base>/steps.json``.
    *relay* copies the shell's output to stdout (the recording)."""
    from scenarios.harness.session import session_env

    session = ctx.session
    env = session_env(ctx)
    env["PS1"] = PS1
    child = pexpect.spawn(
        "bash",
        ["--norc", "--noprofile", "-i"],
        cwd=str(ctx.root if ctx.root.exists() else ctx.base),
        env=env,
        dimensions=(session.rows, session.cols),
        timeout=30,
    )
    term = Terminal(
        child=child, rows=session.rows, cols=session.cols, relay=relay
    )
    term.config = ctx.config
    results: list[dict[str, Any]] = []
    try:
        term.wait_stream(PROMPT_RE, timeout=30)
        term.pump(0.6)
        for step in session.steps:
            results.append(_step(term, step))
        term.pump(END_HOLD)
        term.send("exit\r")
        try:
            child.expect(pexpect.EOF, timeout=15)
        except pexpect.TIMEOUT:
            pass
    finally:
        if child.isalive():
            child.close(force=True)
    (ctx.base / "steps.json").write_text(json.dumps(results, indent=2) + "\n")
    return results


def _step(term: Terminal, step: dict[str, Any]) -> dict[str, Any]:
    step_id = str(step["id"])
    timeout = float(step.get("timeout", 300))
    term.emit(STEP_MARKER.format(id=step_id))
    for node in _as_list(step.get("node")):
        term.emit(NODE_MARKER.format(id=node))
    overlay = (
        _overlay(
            rows=term.rows,
            cols=term.cols,
            relay=term.relay,
            where=step["tui"],
        )
        if step.get("tui")
        else None
    )
    if step.get("say"):
        term.type("# " + str(step["say"]), pace=COMMAND_PACE)
        term.pump(0.5)
        term.send("\r")
        term.wait_stream(PROMPT_RE, timeout=10)
        term.pump(0.3)
    started = len(term.stream)
    if step.get("run"):
        term.type(str(step["run"]), pace=float(step.get("pace", COMMAND_PACE)))
        term.pump(0.5)
        term.mark = len(term.stream)
        term.send("\r")
    for action in step.get("screen") or []:
        _action(term, action, overlay=overlay, timeout=min(timeout, 90))
    status = 0
    output = ""
    if step.get("run"):
        match = term.wait_stream(PROMPT_RE, timeout=timeout)
        status = int(match.group(1))
        output = term.text_since(started)
        for text in _as_list(step.get("expect")):
            if text not in output:
                raise SessionError(
                    f"step {step_id}: {text!r} is not in the output:\n"
                    f"{output[-3000:]}"
                )
        wanted = step.get("exit", 0)
        if wanted == "nonzero":
            if status == 0:
                raise SessionError(f"step {step_id}: expected a failure, got 0")
        elif status != int(wanted):
            raise SessionError(
                f"step {step_id}: exit status {status}, expected {wanted}:\n"
                f"{output[-3000:]}"
            )
    term.pump(float(step.get("after", AFTER_STEP)))
    _dump_screen(term, f"step-{step_id}-end")
    # ``output`` is for the session's ``collect`` hook (numbers the program
    # printed); it holds paths and times, so it never goes into the record.
    return {"id": step_id, "exit": status, "output": output}


def main() -> int:
    """Recorded entry point (``asciinema rec --command python -m ...``):
    ``SESSION_ID`` names the session, ``SESSION_BASE`` the folder
    ``python -m scenarios.harness.session <id> --materialize`` built."""
    from scenarios.harness.session import context_for, load_session

    session = load_session(os.environ["SESSION_ID"])
    ctx = context_for(session, Path(os.environ["SESSION_BASE"]))
    try:
        drive(ctx, relay=True)
    except SessionError as error:
        sys.stdout.write("\x1b[0m\r\n")
        print(f"session {session.id} failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
