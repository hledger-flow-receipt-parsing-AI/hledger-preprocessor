"""Terminal sessions: one real run of the real program in a real shell.

A labelling scenario (``scenarios/<id>.yaml``) covers one receipt in the
labelling TUI.  A *session* covers everything else a person does in a
terminal: the rules screen, the tag backlog, a backup and its restore, the
pipeline, training the local AI.  ``scenarios/sessions/<slug>.yaml`` declares

* ``root``     how the invented finance root is built (from a labelling
               scenario's fixtures, plus rows, rules and files of its own);
* ``steps``    the commands typed at the shell prompt and, for a TUI, what is
               waited for on the screen and which keys are pressed;
* ``expect``   what must be true of the files afterwards;
* ``dag``      DAG node texts filled from the facts of the run;

and ONE real run (``gifs/automation/session_driver.py``) produces the golden
run record (``scenarios/_runs/session_<slug>.run.json``), the DAG overlay,
and, recorded under asciinema, the demo video with its marker sidecar.

CLI::

    python -m scenarios.harness.session categorise            # run + print
    python -m scenarios.harness.session categorise --update   # write golden
    python -m scenarios.harness.session categorise --check    # diff vs golden
    python -m scenarios.harness.session categorise --materialize [--base DIR]
    python -m scenarios.harness.session categorise --info     # shell vars
    python -m scenarios.harness.session categorise --facts-of DIR [--update]
                                  # fingerprint of the run a recording left
                                  # in DIR; --update makes it the golden
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import shlex
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .manifest import REPO_ROOT, RUNS_DIR, SCENARIOS_DIR, load_manifest

SESSIONS_DIR = SCENARIOS_DIR / "sessions"
BASE_PLACEHOLDER = "<BASE>"


@dataclass
class Session:
    """Typed view over a session manifest."""

    path: Path
    data: dict[str, Any]

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def slug(self) -> str:
        return self.id.lower().replace("-", "_").replace(".", "_")

    @property
    def title(self) -> str:
        return self.data.get("title", self.id)

    @property
    def stories(self) -> list[str]:
        return list(self.data.get("stories") or [])

    @property
    def gif_video(self) -> str:
        return self.data["gif_video"]

    @property
    def demo_dir(self) -> str:
        return self.data["demo_dir"]

    @property
    def rows(self) -> int:
        return int((self.data.get("terminal") or {}).get("rows", 36))

    @property
    def cols(self) -> int:
        return int((self.data.get("terminal") or {}).get("cols", 120))

    @property
    def tui_node(self) -> str:
        """DAG node of the labelling questions, when the session labels a
        receipt: the labeller's focus markers become ``<tui_node>__<id>``
        in the sidecar (the receipt highlights of the story page)."""
        return str(self.data.get("tui_node", "tui"))

    @property
    def root_spec(self) -> dict[str, Any]:
        return self.data.get("root") or {}

    @property
    def env_spec(self) -> dict[str, Any]:
        return self.data.get("env") or {}

    @property
    def steps(self) -> list[dict[str, Any]]:
        return list(self.data.get("steps") or [])

    @property
    def expect(self) -> dict[str, Any]:
        return self.data.get("expect") or {}

    @property
    def dag(self) -> dict[str, Any]:
        return self.data.get("dag") or {}

    @property
    def run_record_path(self) -> Path:
        return RUNS_DIR / f"session_{self.slug}.run.json"

    @property
    def sidecar_path(self) -> Path:
        return (
            REPO_ROOT
            / "gifs"
            / self.demo_dir
            / "output"
            / f"{self.gif_video}_markers.json"
        )

    def hooks(self) -> Any:
        """The session's optional Python module (``hooks:`` in the
        manifest) with ``setup(ctx)`` and/or ``collect(ctx)``."""
        name = self.data.get("hooks")
        return importlib.import_module(name) if name else None


@dataclass
class Context:
    """Where a session's run lives on disk."""

    session: Session
    base: Path
    root: Path
    home: Path
    config: Path
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def stubs(self) -> Path:
        return self.base / "stubs"


def session_path_for(name: str) -> Path:
    p = Path(name)
    if p.suffix == ".yaml" and p.exists():
        return p
    slug = name.lower().replace("-", "_").replace(".", "_")
    candidate = SESSIONS_DIR / f"{slug}.yaml"
    if candidate.exists():
        return candidate
    for path in sorted(SESSIONS_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        if data.get("id") == name or data.get("gif_video") == name:
            return path
    raise FileNotFoundError(
        f"No session manifest for {name!r} (looked in {SESSIONS_DIR})"
    )


def load_session(name: str) -> Session:
    path = session_path_for(name)
    return Session(path=path, data=yaml.safe_load(path.read_text()))


def all_sessions() -> list[Session]:
    out: list[Session] = []
    for path in sorted(SESSIONS_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        if isinstance(data, dict) and "id" in data and "steps" in data:
            out.append(Session(path=path, data=data))
    return out


def session_for_video(*, gif_video: str) -> Session | None:
    """The session that records the video *gif_video*, if any."""
    return next((s for s in all_sessions() if s.gif_video == gif_video), None)


def default_base(session: Session) -> Path:
    return Path(tempfile.gettempdir()) / f"hp_session_{session.slug}"


def context_for(session: Session, base: Path) -> Context:
    root_name = str(session.root_spec.get("folder", "finance"))
    root = base / root_name
    return Context(
        session=session,
        base=base,
        root=root,
        home=base / "home",
        config=root / "config.yaml",
    )


# ---------------------------------------------------------------------------
# The invented finance root
# ---------------------------------------------------------------------------
def _golden_label(*, scenario_id: str, root: Path) -> dict[str, Any]:
    """The label the scenario's real labeller run wrote (its golden record),
    with the root path filled in."""
    manifest = load_manifest(scenario_id)
    record = json.loads(manifest.run_record_path.read_text())
    return json.loads(json.dumps(record["label"]).replace("<ROOT>", str(root)))


def materialize_session(session: Session, base: Path) -> Context:
    """Build the session's folder: ``<base>/<finance root>``, ``<base>/home``
    (a fresh home directory: nothing of the real one is read or written) and
    ``<base>/stubs``.  Wipes what was there, so every run starts the same."""
    from .materialize import materialize

    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    ctx = context_for(session, base)
    ctx.home.mkdir()
    ctx.stubs.mkdir()
    spec = session.root_spec

    scenario_id = spec.get("scenario")
    if scenario_id:
        manifest = load_manifest(scenario_id)
        paths = materialize(manifest, str(ctx.root))
        ctx.extra["paths"] = paths
        if spec.get("label_from_run"):
            folder = ctx.root / "receipt_labels" / "label-of-the-real-run"
            folder.mkdir(parents=True)
            (folder / "receipt_image_to_obj_label.json").write_text(
                json.dumps(
                    _golden_label(scenario_id=scenario_id, root=ctx.root),
                    indent=4,
                )
            )
        rows = spec.get("bank_rows") or []
        if rows:
            csv_path = Path(paths["csv"])
            kept = csv_path.read_text().rstrip("\n").split("\n")
            if spec.get("replace_bank_rows"):
                kept = kept[:1]  # the header; the session lists every row
            csv_path.write_text("\n".join(kept + list(rows)) + "\n")
        rules = spec.get("rules") or []
        if rules or spec.get("demo_rules") is False:
            rules_path = ctx.root / "categorisation_rules.yaml"
            store = yaml.safe_load(rules_path.read_text())
            if spec.get("demo_rules") is False:
                # Only the session's own rules: the scenario's shop has no
                # rule yet (the rules screen is where it gets one).
                store["rules"] = []
            next_id = max((r["id"] for r in store["rules"]), default=0) + 1
            for offset, rule in enumerate(rules):
                store["rules"].append({"id": next_id + offset, **rule})
            rules_path.write_text(yaml.safe_dump(store, sort_keys=False))
    else:
        ctx.root.mkdir(parents=True)

    for rel, text in (spec.get("files") or {}).items():
        target = ctx.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    if session.env_spec.get("stub_plot", True):
        # No dashboard window: the pipeline's last step is a no-op here.
        stub = ctx.stubs / "hledger_plot"
        stub.write_text("#!/bin/sh\nexit 0\n")
        stub.chmod(0o755)

    hooks = session.hooks()
    if hooks is not None and hasattr(hooks, "setup"):
        hooks.setup(ctx)
    return ctx


def session_env(ctx: Context) -> dict[str, str]:
    """The environment of the session's shell: a fresh HOME, the Python
    environment and the stubs first on PATH, a plain prompt."""
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    env_bin = str(Path(sys.executable).parent)
    local_bin = str(Path.home() / ".local" / "bin")
    path = [str(ctx.stubs), env_bin, local_bin]
    path += [p for p in env.get("PATH", "").split(os.pathsep) if p not in path]
    inputrc = ctx.base / "inputrc"
    inputrc.write_text("set enable-bracketed-paste off\n")
    env.update(
        {
            "HOME": str(ctx.home),
            "PATH": os.pathsep.join(path),
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "MPLBACKEND": "Agg",
            "HLEDGER_PREPROCESSOR_HEADLESS": "1",
            "TUI_LABELLER_FOCUS_MARKERS": "1",
            "INPUTRC": str(inputrc),
            "HISTFILE": "/dev/null",
            "PYTHONWARNINGS": "ignore",
            "TF_CPP_MIN_LOG_LEVEL": "3",
            "GIT_AUTHOR_NAME": "Demo User",
            "GIT_AUTHOR_EMAIL": "demo@example.org",
            "GIT_COMMITTER_NAME": "Demo User",
            "GIT_COMMITTER_EMAIL": "demo@example.org",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    env.pop("PROMPT_COMMAND", None)
    for key, value in (ctx.session.env_spec.get("set") or {}).items():
        env[key] = str(value).replace("{base}", str(ctx.base))
    return env


# ---------------------------------------------------------------------------
# Facts, golden record, checks
# ---------------------------------------------------------------------------
def _normalise(obj: Any, base: str) -> Any:
    if isinstance(obj, str):
        return obj.replace(base, BASE_PLACEHOLDER)
    if isinstance(obj, list):
        return [_normalise(x, base) for x in obj]
    if isinstance(obj, dict):
        return {k: _normalise(v, base) for k, v in obj.items()}
    return obj


def collect_facts(ctx: Context) -> dict[str, Any]:
    """What the run left on disk, as the session's ``collect`` hook reads
    it: deterministic values only (no times, no temporary paths)."""
    hooks = ctx.session.hooks()
    facts: dict[str, Any] = {}
    if hooks is not None and hasattr(hooks, "collect"):
        facts = dict(hooks.collect(ctx))
    return _normalise(facts, str(ctx.base))


def fingerprint(*, facts: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    payload = json.dumps(
        {"facts": facts, "steps": steps}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_record(ctx: Context, step_results: list[dict[str, Any]]) -> dict:
    facts = collect_facts(ctx)
    steps = [
        {"id": r["id"], "exit": r["exit"]} for r in step_results if "id" in r
    ]
    return {
        "session": ctx.session.id,
        "title": ctx.session.title,
        "gif_video": ctx.session.gif_video,
        "facts": facts,
        "steps": steps,
        "fingerprint": fingerprint(facts=facts, steps=steps),
    }


def check_expectations(session: Session, record: dict[str, Any]) -> list[str]:
    """``expect:`` of the manifest against the run's facts; returns the
    differences (empty = as declared)."""
    problems: list[str] = []
    facts = record["facts"]
    for key, wanted in session.expect.items():
        if key not in facts:
            problems.append(f"fact {key!r} missing (have {sorted(facts)})")
        elif facts[key] != wanted:
            problems.append(f"{key}: expected {wanted!r}, got {facts[key]!r}")
    return problems


def run(session: Session, base: Path | None = None) -> dict[str, Any]:
    """Materialise, drive the real session headlessly, return the record."""
    from gifs.automation.session_driver import drive

    base = base or default_base(session)
    attempts = int(os.environ.get("SESSION_RUN_ATTEMPTS", "2"))
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        ctx = materialize_session(session, base)
        try:
            results = drive(ctx, relay=False)
        except Exception as error:  # a slow machine can lose a keystroke
            last = error
            print(
                f"  session {session.id}: attempt {attempt}/{attempts} "
                f"failed: {type(error).__name__}: {error}",
                file=sys.stderr,
            )
            continue
        return build_record(ctx, results)
    assert last is not None
    raise last


def write_golden(session: Session, record: dict[str, Any]) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    session.run_record_path.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


def load_golden(session: Session) -> dict[str, Any] | None:
    if session.run_record_path.exists():
        return json.loads(session.run_record_path.read_text())
    return None


def step_captions(session: Session) -> dict[str, str]:
    """``{step id: caption}`` for the steps that have one."""
    return {
        str(s["id"]): str(s["caption"]).strip()
        for s in session.steps
        if s.get("id") and s.get("caption")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("session", help="Session id, slug or video stem")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--materialize", action="store_true")
    parser.add_argument("--info", action="store_true")
    parser.add_argument("--base", default=None)
    parser.add_argument(
        "--facts-of",
        default=None,
        metavar="BASE",
        help=(
            "Do not run; print the fingerprint of the run a recording left "
            "in BASE (with its step results in BASE/steps.json)."
        ),
    )
    args = parser.parse_args(argv)
    session = load_session(args.session)
    base = Path(args.base) if args.base else default_base(session)

    if args.info:
        values = {
            "SESSION_ID": session.id,
            "SESSION_SLUG": session.slug,
            "DEMO_DIR": session.demo_dir,
            "DEMO_TITLE": session.title,
            "GIF_VIDEO": session.gif_video,
            "SESSION_ROWS": session.rows,
            "SESSION_COLS": session.cols,
            "SESSION_BASE": base,
            "TUI_NODE": session.tui_node,
        }
        for key, value in values.items():
            print(f"{key}={shlex.quote(str(value))}")
        return 0
    if args.materialize:
        ctx = materialize_session(session, base)
        print(ctx.base)
        return 0
    if args.facts_of:
        ctx = context_for(session, Path(args.facts_of))
        results = json.loads((ctx.base / "steps.json").read_text())
        record = build_record(ctx, results)
        problems = check_expectations(session, record)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        if args.update:
            # The run that was recorded becomes the golden: video, tests
            # and diagram are then one and the same run.
            write_golden(session, record)
        print(record["fingerprint"])
        return 0

    record = run(session, base=base)
    print(json.dumps(record["facts"], indent=2, ensure_ascii=False))
    problems = check_expectations(session, record)
    if problems:
        print("\nNot as the manifest expects:", file=sys.stderr)
        print("\n".join(f"  {p}" for p in problems), file=sys.stderr)
        return 1
    if args.update:
        write_golden(session, record)
        print(f"\nWrote golden run record -> {session.run_record_path}")
        return 0
    if args.check:
        golden = load_golden(session)
        if golden is None:
            print("No golden run record; run with --update.", file=sys.stderr)
            return 2
        if (
            golden.get("facts") != record["facts"]
            or golden.get("steps") != record["steps"]
        ):
            print(
                "\nRun record DIFFERS from golden. Re-run with --update if "
                "the new behaviour is intended.",
                file=sys.stderr,
            )
            return 1
        print("\nRun record matches golden.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
