"""The reviewer's perf.py with one more case, nan. One sample per fresh process.

Usage: perf-nan.py base|head jql|keys|unfinished|rules|nan save|walk (base is 8558b43)."""

import gc
import json
import resource
import sys
import tempfile
import time
import tracemalloc
from itertools import islice

from backend.app.main import create_app
from backend.app.models import Node
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

tree, case, mode = sys.argv[1:]
unit = 1024**2 if sys.platform == "darwin" else 1024


def rss():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit, 1)


def value():
    if case == "jql":
        return "tool_jira", {"jql": "x" * 24_000_000}
    if case == "keys":
        return "retrieve", {"filter": {str(i): "a" * 10 for i in range(1_000_000)}}
    if case == "unfinished":
        return "agent", {"output_schema": "{" + "x " * 12_000_000}
    if case == "rules":
        return "verify_extraction", {
            "field_rules": [{"field": "/a", "kind": "enum", "allowed_values": ["x" * 300000]}] * 64
        }
    if case == "nan":  # Added for the review fix (R3): the text is read again to count null for each NaN.
        return "agent", {"output_schema": {"a": [float("nan")] * 4_700_000}}
    raise ValueError(case)


def make():
    kind, config = value()
    doc = {"name": "draft", "nodes": [{"id": "n", "type": kind, "config": config}], "edges": []}
    return json.dumps(doc).encode()


if mode == "save":
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(
            f"sqlite:///{tmp}/perf.db", Fernet.generate_key(), auth_enabled=False, embedded_worker=False
        )
        with TestClient(app) as client:
            client.get("/api/health")
            data = make()
            gc.collect()
            start = rss()
            t = time.perf_counter()
            res = client.post("/api/workflows", content=data, headers={"Content-Type": "application/json"})
            elapsed = time.perf_counter() - t
            print(
                tree,
                case,
                "bytes",
                len(data),
                "status",
                res.status_code,
                "elapsed_s",
                round(elapsed, 3),
                "peak_RSS_MiB_before_after",
                start,
                rss(),
            )
else:
    from backend.app.setting_limits import limit_errors

    kind, config = value()
    obj = Node(id="n", type=kind, config=config)

    def walk():
        return len(list(islice(limit_errors(obj), 20)))

    gc.collect()
    before = rss()
    t = time.perf_counter()
    result = walk()
    elapsed = time.perf_counter() - t
    after = rss()
    gc.collect()
    tracemalloc.start()
    assert result == walk()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(
        tree,
        case,
        "walk only",
        "errors",
        result,
        "elapsed_s",
        round(elapsed, 3),
        "peak_RSS_MiB_before_after",
        before,
        after,
        "traced_extra_bytes_separate_pass",
        peak,
    )
