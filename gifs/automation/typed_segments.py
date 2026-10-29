"""Render the typed INPUT segments of a scenario video from its real fixtures.

Allowed by design: the config, the categories, the opening journal and the
bank CSV are *inputs* authored in the manifest; showing them being typed is a
display technique, and the text shown is byte-for-byte the file the real run
used (read back from the materialised finance root).  Outputs (labels,
journals) are never rendered this way.

Each segment is produced with ``yaml_typing_gif.make_segmented_typing_gif`` so
it carries per-section markers (DAG node ids from the manifest's
``recording.segment_markers``), then converted to MP4 for stitching.

    python -m gifs.automation.typed_segments --scenario US-2b.3 \
        --root /tmp/hledger_scenario_us_2b_3 \
        --out gifs/2b_label_foreign_currency/output
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gifs.automation import gif_to_mp4  # noqa: E402
from gifs.automation.yaml_typing_gif import (  # noqa: E402
    make_segmented_typing_gif,
)

ROWS = 35
COLS = 85


def _dump(obj) -> str:
    return yaml.safe_dump(obj, sort_keys=False, default_flow_style=False)


def config_fragments(
    *, config_path: Path, markers: dict
) -> list[tuple[str, str]]:
    """Split the materialised config.yaml into typed fragments with markers.

    One fragment per account (``segment_markers.config.accounts`` in config
    order) followed by the shared sections.  The text IS the materialised
    config; only the presentation is split so the DAG can point at each part.
    """
    config = yaml.safe_load(config_path.read_text())
    account_ids: list[str] = list(markers.get("accounts", []))
    accounts = config.get("account_configs", [])
    if len(account_ids) != len(accounts):
        raise ValueError(
            f"segment_markers.config.accounts lists {len(account_ids)} ids but "
            f"the config has {len(accounts)} account_configs"
        )
    fragments: list[tuple[str, str]] = []
    for i, (acc, marker) in enumerate(zip(accounts, account_ids)):
        body = _dump([acc])  # "- key: value" list item form
        text = ("account_configs:\n" if i == 0 else "") + "\n".join(
            "  " + line if line else line for line in body.splitlines()
        )
        fragments.append((text + "\n", marker))
    for section, default_marker in (
        ("dir_paths", "dirp_default"),
        ("file_names", "fnames_default"),
        ("categorisation", "catcfg_default"),
        ("matching_algo", "malgo_default"),
    ):
        if section in config:
            fragments.append(
                (
                    _dump({section: config[section]}),
                    markers.get(section, default_marker),
                )
            )
    return fragments


def categories_fragments(
    *, categories_path: Path, marker: str
) -> list[tuple[str, str]]:
    """One fragment per top-level category so each gets ``<marker>__<key>``."""
    categories = yaml.safe_load(categories_path.read_text()) or {}
    return [
        (_dump({key: value}), f"{marker}__{key}")
        for key, value in categories.items()
    ]


def _write_fragments(
    fragments: list[tuple[str, str]], tmp: Path, stem: str
) -> list[str]:
    specs: list[str] = []
    for i, (text, marker) in enumerate(fragments):
        path = tmp / f"{stem}_{i:02d}.frag"
        path.write_text(text)
        specs.append(f"{path}={marker}")
    return specs


def _gif_to_mp4(gif: Path) -> Path:
    return gif_to_mp4.convert(gif=gif)


def render_segment(
    *,
    name: str,
    fragments: list[tuple[str, str]],
    title: str,
    out_dir: Path,
    parent_marker: str | None = None,
) -> Path:
    """Render one typed segment (GIF + sidecar + MP4); return the MP4 path.

    *parent_marker* (e.g. ``cat_basic`` for the ``cat_basic__*`` children) is
    written into the sidecar at the time of its first child, so the DAG node
    itself carries a real timestamp.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    gif = out_dir / f"{name}.gif"
    with tempfile.TemporaryDirectory(prefix="typed_segment_") as tmp:
        specs = _write_fragments(fragments, Path(tmp), name)
        segments = []
        for spec in specs:
            path, marker = spec.rsplit("=", 1)
            segments.append((path, marker))
        make_segmented_typing_gif(
            segments=segments,
            output_file=gif,
            markers_output=out_dir / f"{name}_markers.json",
            title=title,
            rows=ROWS,
            cols=COLS,
        )
    if parent_marker:
        _add_parent_marker(
            sidecar_path=out_dir / f"{name}_markers.json",
            parent_marker=parent_marker,
        )
    return _gif_to_mp4(gif)


def _add_parent_marker(*, sidecar_path: Path, parent_marker: str) -> None:
    """Stamp *parent_marker* at the time of its earliest ``parent__child``."""
    sidecar = json.loads(sidecar_path.read_text())
    children = [
        t
        for key, t in sidecar["markers"].items()
        if key.startswith(parent_marker + "__")
    ]
    if children:
        sidecar["markers"][parent_marker] = min(children)
        sidecar_path.write_text(json.dumps(sidecar, indent=2) + "\n")


def render_input_segments(
    *, scenario_id: str, root: Path, out_dir: Path
) -> dict[str, Path]:
    """Render every typed input segment listed in ``recording.stitch``.

    Returns ``{segment_name: mp4_path}`` for ``config``, ``categories``,
    ``starting_journal`` and ``bank_csv`` (whichever the manifest lists).
    """
    from scenarios.harness import load_manifest

    manifest = load_manifest(scenario_id)
    recording = manifest.data.get("recording", {})
    markers = recording.get("segment_markers", {})
    wanted = set(recording.get("stitch", []))
    slug = manifest.slug
    config = yaml.safe_load((root / "config.yaml").read_text())
    produced: dict[str, Path] = {}

    if "config" in wanted:
        produced["config"] = render_segment(
            name=f"{slug}_config",
            fragments=config_fragments(
                config_path=root / "config.yaml",
                markers=markers.get("config", {}),
            ),
            title="config.yaml",
            out_dir=out_dir,
        )
    if "categories" in wanted:
        categories_marker = markers.get("categories", "cat_basic")
        produced["categories"] = render_segment(
            name=f"{slug}_categories",
            fragments=categories_fragments(
                categories_path=root
                / config["file_names"]["categories_filename"],
                marker=categories_marker,
            ),
            title=config["file_names"]["categories_filename"],
            out_dir=out_dir,
            parent_marker=categories_marker,
        )
    if "starting_journal" in wanted:
        journal = root / config["file_names"]["start_journal_filepath"]
        produced["starting_journal"] = render_segment(
            name=f"{slug}_starting_journal",
            fragments=[
                (
                    journal.read_text(),
                    markers.get("starting_journal", "start_2024_1000eur"),
                )
            ],
            title=journal.name,
            out_dir=out_dir,
        )
    if "bank_csv" in wanted:
        csv_accounts = [
            a for a in config["account_configs"] if a.get("input_csv_filename")
        ]
        if not csv_accounts:
            raise ValueError(
                "stitch lists bank_csv but the config has no CSV account"
            )
        csv_path = root / csv_accounts[0]["input_csv_filename"]
        produced["bank_csv"] = render_segment(
            name=f"{slug}_bank_csv",
            fragments=[
                (csv_path.read_text(), markers.get("bank_csv", "csv_row"))
            ],
            title=csv_path.name,
            out_dir=out_dir,
        )
    return produced


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", required=True)
    parser.add_argument(
        "--root", required=True, type=Path, help="materialised finance root"
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    produced = render_input_segments(
        scenario_id=args.scenario, root=args.root, out_dir=args.out
    )
    for name, path in produced.items():
        print(f"  {name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
