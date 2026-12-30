"""Run with PYTHONPATH pointing to an archived tree. No worker or external service."""

import json
import tempfile
from pathlib import Path

from backend.app.main import create_app
from backend.app.registry import REGISTRY
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError


def draft(kind, cfg, name="n", flow=False):
    node = {"id": name, "type": kind, "config": cfg}
    w = {"name": "draft", "nodes": [node], "edges": []}
    if flow:
        node["inputs"] = {"input": "start.message"}
        w["nodes"] = [
            {"id": "start", "type": "chat_input"},
            node,
            {"id": "end", "type": "response", "inputs": {"text": name + ".text"}},
        ]
        w["edges"] = [
            {"id": "one", "source": "start", "target": name},
            {"id": "two", "source": name, "target": "end"},
        ]
    return w


def valid(kind, cfg):
    try:
        REGISTRY[kind].config_model.model_validate(cfg)
        return True
    except ValidationError:
        return False


def call(method, path, obj, pad=False):
    data = json.dumps(obj, ensure_ascii=True).encode()
    headers = {"Content-Type": "application/json"}
    if pad:
        headers["Content-Length"] = str(len(data)).zfill(19)
    return client.request(method, path, content=data, headers=headers)


def save(w, pad=False):
    return call("POST", "/api/workflows", w, pad)


def read(r):
    return client.get("/api/workflows/" + r.json()["id"]).json()


def alter(saved, w):
    obj = read(saved)
    return call("PUT", "/api/workflows/" + obj["id"], dict(w, updated_at=obj["updated_at"]))


def measured(text):
    return {"output_schema": {"description": text}}


def check():
    for kind in ("llm", "agent", "query"):
        for value in [1, 1.01, "1.5", 2, 2.01]:
            cfg = {"provider": "claude", "temperature": value}
            w = draft(kind, cfg)
            r = save(w)
            dest = save(draft(kind, {"provider": "claude", "temperature": 1}))
            u = alter(dest, w)
            actual = read(dest)["workflow"]["nodes"][0]["config"]["temperature"]
            print(
                kind,
                repr(value),
                "model",
                valid(kind, cfg),
                "post",
                r.status_code,
                "put",
                u.status_code,
                "read-back",
                repr(actual),
            )
    marker = "SYNTHETIC_MARKER"
    for label, kind, cfg, block in [
        ("id", "agent", {"system": "x" * 20001}, marker),
        ("id also in setting", "agent", {"credential_id": marker, "system": "x" * 20001}, marker),
        ("value", "agent", {"system": marker + "x" * 20001}, "n"),
        ("unknown", "agent", {marker: "x", "system": "x" * 20001}, "n"),
        ("free key", "retrieve", {"filter": {marker: "x" * 241}}, "n"),
        ("case id", "switch", {"cases": [{"id": marker * 8}]}, "n"),
    ]:
        r = save(draft(kind, cfg, block))
        print(label, r.status_code, "reflected", marker in r.text, r.json().get("detail"))
    outer = draft("agent", {})
    outer["nodes"][0][marker] = "unused"
    response = save(outer)
    print("extra node field", response.status_code, "reflected", marker in response.text)
    for label, cfg in [
        ("boundary", {"system": "😺" * 20000, "max_steps": "12"}),
        ("at schema cap", measured("a" * (20000 - len(json.dumps({"description": ""}))))),
        ("float cap", {"temperature": "2.0000000000000001"}),
        ("strictly over as decimal", {"max_steps": "12.0000000000000001"}),
        ("high exponent", {"max_steps": "2e3"}),
        ("unfinished", {"model": "", "max_steps": "x"}),
    ]:
        w = draft("agent", cfg, flow=True)
        r = save(w)
        v = call("POST", "/api/runs", {"workflow": w, "message": "test"})
        print(label, "model", valid("agent", cfg), "run submit", v.status_code, "save", r.status_code)
    w = draft("agent", {}, flow=True)
    print(
        "padded matching Content-Length",
        "run submit",
        call("POST", "/api/runs", {"workflow": w}).status_code,
        "normal save",
        save(w).status_code,
        "padded save",
        save(w, True).status_code,
    )
    # FastAPI accepts this nonstandard constant. Does a draft remain saveable after reload?
    schema = {"default": float("nan"), "description": ""}
    schema["description"] = "x" * (20000 - len(json.dumps(schema)))
    w = draft("agent", {"output_schema": schema}, flow=True)
    r = save(w)
    if r.status_code == 201:
        saved = read(r)["workflow"]
        stored = saved["nodes"][1]["config"]["output_schema"]
        print(
            "NaN schema, before/after",
            len(json.dumps(schema)),
            len(json.dumps(stored)),
            "default after",
            repr(stored["default"]),
            "save",
            r.status_code,
            "model before/after",
            valid("agent", {"output_schema": schema}),
            valid("agent", {"output_schema": stored}),
            "unchanged PUT",
            alter(r, saved).status_code,
        )
    # Strict JSON, very large exponent. A nonfinite input can shrink on storage.
    sch = {"default": float("inf"), "description": ""}
    sch["description"] = "x" * (20001 - len(json.dumps(sch)))
    data = json.dumps(draft("agent", {"output_schema": sch}, flow=True)).replace("Infinity", "1e400")
    r = client.post("/api/workflows", content=data, headers={"Content-Type": "application/json"})
    print("1e400 schema", r.status_code)
    if r.status_code == 201:
        print("stored size", len(json.dumps(read(r)["workflow"]["nodes"][1]["config"]["output_schema"])))


with tempfile.TemporaryDirectory() as tmp:
    app = create_app(
        f"sqlite:///{Path(tmp) / 'test.db'}",
        Fernet.generate_key(),
        auth_enabled=False,
        embedded_worker=False,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        check()
