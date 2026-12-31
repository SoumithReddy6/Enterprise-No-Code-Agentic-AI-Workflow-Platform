"""Compare constructor acceptance with the draft guard. A model can refuse an unfinished draft."""

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from backend.app.models import Node
from backend.app.registry import REGISTRY
from backend.app.setting_limits import limit_errors
from backend.tests.test_workflow_save_limits import (
    VALIDATOR_LIMITS,
    at_and_over,
    schema_limits,
)
from pydantic import ValidationError

seen = Counter()
wrong = []


def examine(kind, cfg, tag):
    model = REGISTRY[kind].config_model
    try:
        model.model_validate(cfg)
    except ValidationError:
        seen["model refused"] += 1
        return
    seen["model accepted"] += 1
    errors = list(limit_errors(Node(id="n", type=kind, config=cfg)))
    if errors:
        wrong.append((kind, tag, errors))


for p in sorted(Path("examples").rglob("*.json")):
    for n in json.loads(p.read_text()).get("nodes", []):
        examine(n["type"], n.get("config", {}), p.name)
for kind, definition in REGISTRY.items():
    schema = definition.config_model.model_json_schema()
    examine(kind, {}, "defaults")
    for path, keyword, bound, make in schema_limits(schema, schema.get("$defs", {})):
        seen["declared paths"] += 1
        here, above = at_and_over(keyword, bound)
        vals = [here, above]
        if keyword == "maximum":
            vals += [
                str(here),
                str(above),
                f"{here}.0",
                f"{here}.0000000000000000001",
                f"{here}e0",
                f"  {here} ",
                f"{here}0e-1",
                f"0{above}",
            ]
        if keyword == "maxLength":
            vals += [ch * n for ch in ("😀", "é", "\n") for n in (bound, bound + 1)]
        for val in vals:
            examine(kind, make(val), path)
for name, (kind, make, cap, _, _) in VALIDATOR_LIMITS.items():
    for size in (cap - 1, cap, cap + 1):
        examine(kind, make(size), name)
print(dict(seen), "model accepted but save guard refused", len(wrong))
for item in wrong[:5]:
    print(item)
for text in ["12", "12.0000000000000001", "1.20000000000000001e1", "12.00000000001"]:
    cfg = {"max_steps": text}
    print(
        "numeric text",
        text,
        "decimal over",
        Decimal(text) > 12,
        "float over",
        float(text) > 12,
        "save refusal",
        bool(list(limit_errors(Node(id="n", type="agent", config=cfg)))),
    )
