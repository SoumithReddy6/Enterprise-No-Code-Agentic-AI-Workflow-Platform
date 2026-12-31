"""Save, reopen and update. Only small cases are repeated many times."""

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from backend.app.main import create_app
from backend.tests.test_workflow_save_limits import draft
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

CAP = 26 * 1024**2


def packed(obj):
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("Infinity", "1e400").encode()
    )


def trial(workflow, large=False):
    url = "/api/workflows"
    payload = packed(workflow)
    headers = {"content-type": "application/json"}
    saved = c.post(url, content=payload, headers=headers)
    if saved.status_code != 201:
        return (saved.status_code,)
    path = url + "/" + saved.json()["id"]
    opened = c.get(path).json()
    body = packed({**opened["workflow"], "updated_at": opened["updated_at"]})
    result = c.put(path, content=body, headers=headers)
    same = c.get(path).json()["workflow"] == opened["workflow"]
    if large:
        print(
            "post bytes",
            len(payload),
            "post",
            saved.status_code,
            "compact GET document plus timestamp bytes",
            len(body),
            "put",
            result.status_code,
            "unchanged",
            same,
            "reply",
            result.json().get("detail"),
        )
        minimal = packed({**workflow, "updated_at": c.get(path).json()["updated_at"]})
        print(
            "original fields plus timestamp bytes",
            len(minimal),
            "put",
            c.put(path, content=minimal, headers=headers).status_code,
        )
    return (201, result.status_code, same)


def large():
    # All optional fields omitted. The request is already compact.
    doc = {"name": "a", "nodes": [{"id": "a", "type": "tool_jira", "config": {"jql": ""}}]}
    n = CAP - len(packed(doc))
    for slack in (1024, 128, 0):
        doc["nodes"][0]["config"]["jql"] = "x" * (n - slack)
        trial(doc, True)


def small():
    results = Counter()
    for constants in [
        [float("nan")],
        [float("inf")],
        [float("-inf")],
        [None],
        [float("nan")] * 12 + [float("inf")],
        ["NaN", "finite", "é", "🙂", 0.01, -0.0],
    ]:
        for label, kind, field in [
            ("schema", "agent", "output_schema"),
            ("non-text", "agent", "system"),
            ("checks", "verify_extraction", "expected_schema"),
            ("reader", "request_reader", "expected_schema"),
        ]:
            for delta in (-14, -1, 0, 1, 10):
                schema = {"default": constants, "description": ""}
                if kind == "agent":
                    raw = len(json.dumps(schema, ensure_ascii=field == "output_schema"))
                else:
                    from backend.app.request_contracts import ExtractionCheckConfig

                    checks = {
                        k: v.get_default(call_default_factory=True)
                        for k, v in ExtractionCheckConfig.model_fields.items()
                        if k != "expected_schema"
                    }
                    raw = len(
                        json.dumps(
                            dict(checks, expected_schema=schema),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ).encode()
                    )
                schema["description"] = "x" * (20000 + delta - raw)
                res = trial(draft(kind, {field: schema}))
                results[(label, res)] += 1
    for kind, cfg in [
        ("agent", {"provider": "claude", "temperature": float("nan")}),
        ("agent", {"provider": None, "max_steps": "12.0", "model": ""}),
        ("request_reader", {"prepared_replies": [{}, None], "expected_schema": "{"}),
        ("switch", {"cases": [{"id": "a", "when": {}}]}),
        ("retrieve", {"filter": {"k": float("inf")}}),
    ]:
        results[("draft", trial(draft(kind, cfg)))] += 1
    for k, n in sorted(results.items()):
        print(k, n)
    print(
        "failed unchanged updates",
        sum(n for (_, r), n in results.items() if len(r) > 1 and r != (201, 200, True)),
    )


with tempfile.TemporaryDirectory() as tmp:
    app = create_app(
        f"sqlite:///{Path(tmp) / 'test.db'}",
        Fernet.generate_key(),
        auth_enabled=False,
        embedded_worker=False,
    )
    with TestClient(app) as c:
        if sys.argv[1] == "large":
            large()
        else:
            small()
