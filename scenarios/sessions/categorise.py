"""Facts of the rules-screen session, read from the files it left and from
what the program printed."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml


def collect(ctx: Any) -> dict[str, Any]:
    store = yaml.safe_load((ctx.root / "categorisation_rules.yaml").read_text())
    added = [r for r in store["rules"] if r.get("source") == "tui"]
    outputs = {
        step["id"]: str(step.get("output", ""))
        for step in json.loads((ctx.base / "steps.json").read_text())
    }
    screen = outputs["categorise"]
    counted = re.search(
        r"(\d+) uncategorised transaction\(s\) in (\d+) group", screen
    )
    guess = re.search(r"Alt\+a (\S+) \(\d+%\)", screen)
    facts: dict[str, Any] = {
        "rules_total": len(store["rules"]),
        "rules_added": len(added),
        "uncategorised_before": int(counted.group(1)) if counted else -1,
        "groups_before": int(counted.group(2)) if counted else -1,
        # The category the local model proposed first for the first group.
        "ai_guess_group_1": guess.group(1) if guess else "",
        # Payments that had a rule already: what the model learned from.
        "learned_from_payments": (
            len(ctx.session.root_spec["bank_rows"])
            - (int(counted.group(1)) if counted else 0)
        ),
    }
    for number, rule in enumerate(added, start=1):
        condition = rule["match"][0]
        facts[f"rule_{number}_shop"] = condition["value"]
        facts[f"rule_{number}_field"] = condition["field"]
        facts[f"rule_{number}_op"] = condition["op"]
        facts[f"rule_{number}_category"] = rule["target"]
    return facts
