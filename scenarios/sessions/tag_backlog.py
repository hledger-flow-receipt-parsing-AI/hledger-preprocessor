"""Facts of the tag-backlog session, read from the files it left."""

from __future__ import annotations

import json
import re
import subprocess  # nosec B404
from typing import Any

import yaml


def _total(*, journal: str, query: str) -> str:
    """What hledger adds up for the expenses matching *query*."""
    out = subprocess.run(  # nosec B603 B607
        ["hledger", "-f", journal, "balance", "expenses", query],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    match = re.search(r"(\d+\.\d\d)", lines[-1]) if lines else None
    return match.group(1) if match else ""


def collect(ctx: Any) -> dict[str, Any]:
    (label_path,) = (ctx.root / "receipt_labels").glob(
        "*/receipt_image_to_obj_label.json"
    )
    stored = yaml.safe_load((ctx.root / "transaction_tags.yaml").read_text())
    rows = {row["text"].split(" | ")[0]: row for row in stored["transactions"]}
    definitions = yaml.safe_load((ctx.root / "tags.yaml").read_text())
    journal = str(ctx.root / "test_working_dir" / "all-years.journal")
    coffee = rows["Koffiehuis De Boon"]
    bike = rows["Fietsenmaker Spaak"]
    event = definitions["bike-weekend"]
    return {
        "receipt_tags": json.loads(label_path.read_text())["tags"],
        "coffee_tags": coffee["tags"],
        "bike_tags": bike["tags"],
        "bike_tags_text": ", ".join(bike["tags"]),
        "bike_tag_count": len(bike["tags"]),
        "bike_followable": bool(bike.get("traceable", True)),
        "tagged_bank_rows": len(rows),
        "new_event": "bike-weekend",
        "new_event_from": str(event["from"]),
        "new_event_to": str(event["to"]),
        "event_name": "winter-market",
        "event_from": str(definitions["winter-market"]["from"]),
        "event_to": str(definitions["winter-market"]["to"]),
        "winter_market_total": _total(
            journal=journal, query="tag:winter-market"
        ),
        "cargo_bike_total": _total(journal=journal, query="tag:cargo-bike"),
    }
