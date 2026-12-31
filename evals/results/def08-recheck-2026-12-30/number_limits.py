"""Compare complete configs, unfinished drafts and upper bounds across all numeric settings."""

from collections import Counter
from typing import get_args

from annotated_types import Le
from backend.app.models import Node
from backend.app.registry import REGISTRY
from backend.app.setting_limits import limit_errors
from backend.tests.test_workflow_save_limits import READER
from pydantic import ValidationError

defaults = {
    "repeat": {"until": {"contains": "a"}},
    "request_reader": READER,
    "request_router": {"purpose": "p"},
}
totals = Counter()
mistakes = []
for typ, definition in REGISTRY.items():
    model = definition.config_model
    for field, info in model.model_fields.items():
        upper = next((x.le for x in info.metadata if isinstance(x, Le)), None)
        if upper is None:
            continue
        totals["paths"] += 1
        integer = info.annotation is int
        providers = (
            get_args(model.model_fields["provider"].annotation) if field == "temperature" else [None]
        )
        for provider in providers:
            cap = 1 if provider == "claude" else upper
            extra = {"provider": provider} if provider else {}
            model.model_validate({**defaults.get(typ, {}), **extra, field: cap})
            for value, exceeds in [
                (cap, False),
                (cap + 1, True),
                (str(cap), False),
                (str(cap + 1), True),
                (f"{cap}e0", False),
                (f"{cap}.000000000000000000000001", integer),
                (f"{cap}.{'0' * 1000}9", integer),
                (f"{cap}.000001", True),
                (f"{cap}0.0e-1", False),
                ("1e10000000000000000000000", True),
                ("-1e10000000000000000000000", False),
                (f" +{cap}.01 ", True),
                ("1e", False),
                ("NaN", False),
                ("sNaN", False),
                ("9__9", False),
                ("", False),
                ("   ", False),
                ([], False),
                (None, False),
                ("Infinity", True),
                ("1_000_000", True),
            ]:
                for unfinished in (False, True):
                    cfg = {**extra, field: value}
                    if not unfinished:
                        cfg = {**defaults.get(typ, {}), **cfg}
                    elif "model" in model.model_fields:
                        cfg["model"] = ""
                    rejected = bool(list(limit_errors(Node(id="a", type=typ, config=cfg))))
                    try:
                        model.model_validate(cfg)
                        accepted = True
                    except ValidationError:
                        accepted = False
                    totals["cases"] += 1
                    totals["accepted model"] += int(accepted)
                    totals["upper limit refusals"] += int(rejected)
                    if rejected != exceeds or (accepted and rejected):
                        mistakes.append(
                            (
                                typ,
                                field,
                                provider,
                                str(value)[:50],
                                unfinished,
                                accepted,
                                rejected,
                                exceeds,
                            )
                        )
print(dict(totals))
print("wrong upper-limit result or valid model refused", len(mistakes))
for m in mistakes[:10]:
    print(m)
