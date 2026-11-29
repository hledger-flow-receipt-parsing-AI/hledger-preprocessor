"""Derive DAG node content from scenario run records.

Reads each scenario's golden run record and its manifest ``dag.node_bindings``,
fills the label/desc templates from the run's ``facts`` (plus the plain values
``display.display_facts`` derives from them), and writes a single
generated overlay: ``user_stories/dag/userstory_dag_derived.yaml``.

``story_components.build_node_index`` merges this overlay over the hand-authored
``userstory_dag_data.yaml`` (overlay wins for bound nodes' label/desc), so the
DAG shown on the site always reflects the real run output.  The base YAML — with
its comments and anchors — is never rewritten.

CLI::

    python -m scenarios.harness.derive_dag            # all scenarios
    python -m scenarios.harness.derive_dag US-2b.1    # one scenario
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from typing import Any

import yaml
from typeguard import typechecked

from .display import display_facts, fill
from .manifest import REPO_ROOT, Manifest, all_manifests, load_manifest

DERIVED_FILE = REPO_ROOT / "user_stories" / "dag" / "userstory_dag_derived.yaml"


@typechecked
def fixture_values(*, manifest: Manifest) -> dict[str, str]:
    """Template values from the scenario's bank statement rows, the real
    input of the run: ``csv1_date`` (ISO), ``csv1_amount``, ``csv1_signed``
    (``-42.17`` for a payment, ``+`` for money coming in), ``csv1_payee``,
    ``csv2_...`` for the second row, and so on."""
    bank_csv = manifest.fixtures.get("bank_csv") or {}
    header = str(bank_csv.get("header", "")).split(",")
    out: dict[str, str] = {}
    for i, row in enumerate(bank_csv.get("rows") or [], start=1):
        cells = dict(zip(header, next(csv.reader([str(row)]))))
        day = cells.get("date", "")
        m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", day)  # dmy, as configured
        out[f"csv{i}_date"] = (
            f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else day
        )
        out[f"csv{i}_amount"] = cells.get("amount", "")
        # The bank writes what left the account as a plain amount with
        # "debit" beside it; the diagram shows it as money out.
        sign = "+" if cells.get("type", "debit") == "credit" else "-"
        out[f"csv{i}_signed"] = sign + cells.get("amount", "").lstrip("+-")
        out[f"csv{i}_payee"] = cells.get("payee", "")
    return out


def derive_nodes_for(manifest: Manifest) -> dict[str, dict[str, str]]:
    """Return ``{node_id: {label, desc}}`` for one scenario, or {} if no run."""
    if not manifest.run_record_path.exists():
        print(
            f"  (skip {manifest.id}: no run record at "
            f"{manifest.run_record_path.name} — run the harness first)",
            file=sys.stderr,
        )
        return {}
    record = json.loads(manifest.run_record_path.read_text())
    facts = record["facts"]
    # Raw facts plus their plain forms (price paid = handed over - change,
    # "€5", "your wallet"); see display.py.
    values = {
        **facts,
        **fixture_values(manifest=manifest),
        **display_facts(facts=facts),
    }
    bindings = manifest.dag.get("node_bindings", {})
    nodes: dict[str, dict[str, str]] = {}
    for node_id, binding in bindings.items():
        entry: dict[str, str] = {}
        if "label" in binding:
            entry["label"] = fill(template=binding["label"], values=values)
        if "desc" in binding:
            entry["desc"] = fill(template=binding["desc"], values=values)
        if entry:
            nodes[node_id] = entry
    return nodes


def session_row_values(*, session: Any) -> dict[str, str]:
    """Template values from the bank rows a session adds to its books
    (``root.bank_rows``): ``row1_date`` (ISO), ``row1_amount``,
    ``row1_signed`` (``-9.99`` for a payment), ``row1_payee``, ``row2_...``."""
    spec = session.root_spec
    rows = spec.get("bank_rows") or []
    if not rows or not spec.get("scenario"):
        return {}
    header = str(
        load_manifest(spec["scenario"]).fixtures["bank_csv"]["header"]
    ).split(",")
    out: dict[str, str] = {}
    for i, row in enumerate(rows, start=1):
        cells = dict(zip(header, next(csv.reader([str(row)]))))
        day = cells.get("date", "")
        m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", day)
        out[f"row{i}_date"] = (
            f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else day
        )
        out[f"row{i}_amount"] = cells.get("amount", "")
        sign = "+" if cells.get("type", "debit") == "credit" else "-"
        out[f"row{i}_signed"] = sign + cells.get("amount", "").lstrip("+-")
        out[f"row{i}_payee"] = cells.get("payee", "")
    return out


def derive_nodes_for_session(session: Any) -> dict[str, dict[str, str]]:
    """``{node_id: {label, desc}}`` of one terminal session
    (scenarios/sessions/), filled from the facts of its golden run."""
    if not session.run_record_path.exists():
        print(
            f"  (skip session {session.id}: no run record at "
            f"{session.run_record_path.name})",
            file=sys.stderr,
        )
        return {}
    facts = json.loads(session.run_record_path.read_text())["facts"]
    values = {**session_row_values(session=session), **facts}
    # Plain forms computed here, not stored in the run record (rewording
    # never changes a fingerprint): the last part of a category path.
    for key, value in facts.items():
        if isinstance(value, str) and ":" in value and " " not in value:
            values[f"{key}_leaf"] = value.rsplit(":", 1)[-1]
    nodes: dict[str, dict[str, str]] = {}
    for node_id, binding in (session.dag.get("node_bindings") or {}).items():
        entry = {
            key: fill(template=str(binding[key]), values=values)
            for key in ("label", "desc")
            if key in binding
        }
        if entry:
            nodes[node_id] = entry
    return nodes


def derive(
    manifests: list[Manifest], sessions: list[Any] | None = None
) -> dict[str, Any]:
    """The overlay of the labelling scenarios in *manifests* and of the
    terminal sessions (all of them unless *sessions* is given)."""
    from .session import all_sessions

    nodes: dict[str, dict[str, str]] = {}
    generated_from: dict[str, str] = {}
    for session in all_sessions() if sessions is None else sessions:
        s_nodes = derive_nodes_for_session(session)
        if s_nodes:
            nodes.update(s_nodes)
            generated_from[f"session:{session.id}"] = (
                session.run_record_path.name
            )
    for m in manifests:
        m_nodes = derive_nodes_for(m)
        if not m_nodes:
            continue
        # Later scenarios overriding the same node would clash; warn instead.
        for nid, entry in m_nodes.items():
            if nid in nodes and nodes[nid] != entry:
                print(
                    f"  WARNING: node {nid} bound by multiple scenarios with "
                    f"different content; {m.id} wins.",
                    file=sys.stderr,
                )
            nodes[nid] = entry
        generated_from[m.id] = m.run_record_path.name
    return {"nodes": nodes, "generated_from": generated_from}


def write_overlay(overlay: dict[str, Any]) -> None:
    header = (
        "# =============================================================\n"
        "# GENERATED by scenarios/harness/derive_dag.py — DO NOT EDIT.\n"
        "# DAG node label/desc derived from real scenario run records.\n"
        "# Regenerate: python -m scenarios.harness.derive_dag\n"
        "# =============================================================\n"
    )
    DERIVED_FILE.write_text(
        header
        + yaml.safe_dump(
            overlay,
            sort_keys=True,
            default_flow_style=False,
            allow_unicode=True,  # keep "€5" readable in the file
            width=100,
        ),
        encoding="utf-8",
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scenario", nargs="?", help="Scenario id (default: all)"
    )
    args = parser.parse_args(argv)

    # The overlay is one file for everything: one scenario named on the
    # command line still leaves the other scenarios' and sessions' nodes in.
    manifests = all_manifests()
    if args.scenario:
        load_manifest(args.scenario)  # fail early on an unknown id
    overlay = derive(manifests)
    write_overlay(overlay)
    print(
        f"Wrote {len(overlay['nodes'])} derived node(s) from "
        f"{len(overlay['generated_from'])} scenario(s) -> {DERIVED_FILE}"
    )
    for nid, entry in sorted(overlay["nodes"].items()):
        lbl = entry.get("label", "").replace("\n", "\\n")
        print(f"  {nid}: {lbl!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
