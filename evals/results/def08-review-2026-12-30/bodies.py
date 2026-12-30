"""In-process ASGI route tests. Synthetic messages only. No socket or running Relay."""

import asyncio
import base64
import json
import tempfile
from pathlib import Path

from backend.app.kb.management import Management
from backend.app.kb_gateway import KnowledgeServices
from backend.app.main import create_app
from backend.tests.test_compiler import sample
from cryptography.fernet import Fernet

MB = 1024**2
chunk = b"a" * MB
many = [chunk] * 27
draft = json.dumps(sample()).encode()
save = "/api/workflows"


class Local:
    def __init__(self, domain):
        self.domain = domain

    async def call(self, action, tenant="local", payload=None):
        return self.domain.call(action, tenant, payload or {})


async def exchange(label, path, parts, declared=None, method="POST", sse=False, spec="2.3"):
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    if declared is not None:
        headers.append((b"content-length", str(declared).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 1),
        "headers": headers,
    }
    count = 0
    statuses = []
    sent = []
    completed = False
    started = asyncio.Event()

    async def receive():
        nonlocal count
        if sse:
            await started.wait()
        count += 1
        if count > len(parts) or parts[count - 1] is None:
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": parts[count - 1], "more_body": count < len(parts)}

    async def send(msg):
        nonlocal completed
        if msg["type"] == "http.response.start":
            statuses.append(msg["status"])
        else:
            sent.append(msg.get("body", b""))
            started.set()
            completed = not msg.get("more_body", False)

    problem = "-"
    try:
        await asyncio.wait_for(app(scope, receive, send), 4)
    except (RuntimeError, TimeoutError) as exc:
        problem = type(exc).__name__ + " " + str(exc)[:75]
    text = b"".join(sent)
    detail = ""
    if statuses == [413]:
        detail = json.loads(text)["detail"]
    print(
        label,
        "status",
        statuses,
        "receive",
        count,
        "heartbeat",
        b": heartbeat" in text,
        "complete",
        completed,
        "exception",
        problem,
        detail,
    )
    return text


async def probe():
    await exchange("disconnect JSON", save, [draft[:40], None])
    print("workflows after disconnect", len(app.state.store.workflows("local")))
    await exchange("split valid", save, [draft[:13], b"", draft[13:]])
    await exchange("zero padded", save, [draft], str(len(draft)).zfill(19))
    await exchange("over declared", save, [chunk], 27 * MB)
    await exchange("exact JSON + padding", save, [draft] + [b" " * MB] * 25 + [b" " * (MB - len(draft))])
    await exchange("false short", save, many, 1)
    await exchange("no length", save, many)
    await exchange("27 MiB offered to health", "/api/health", many, method="GET")
    await exchange("27 MiB offered to logout", "/api/auth/logout", many)
    await exchange("same logout declared", "/api/auth/logout", many, 27 * MB)
    await exchange("disconnect upload", upload, [chunk, None])
    await exchange("file cap", upload, [chunk] * 25 + [b"b"])
    await exchange("file cap crossed before body cap", upload, many)
    await exchange("body cap first", upload, [chunk] * 25 + [chunk + chunk])
    docs = lambda: management.call("get", "local", {"kb_id": kb})["documents"]
    print("stored documents after partial and over", len(docs()))
    result = await exchange("exact upload", upload, [chunk] * 25)
    if len(docs()) == 1:
        download = management.call(
            "download", "local", {"kb_id": kb, "document_id": json.loads(result)["id"]}
        )
        actual = base64.b64decode(download["content_b64"])
        print("stored bytes", len(actual), "identical", actual == chunk * 25)
    run = app.state.store.create_run(sample(), "test")["id"]
    events = f"/api/runs/{run}/events"
    await exchange("SSE disconnect", events, [b"", None], method="GET", sse=True)
    await exchange("SSE declared", events, many, 27 * MB, method="GET", sse=True)
    await exchange("SSE undeclared", events, many, method="GET", sse=True)
    await exchange("SSE short length", events, many, 1, method="GET", sse=True)
    await exchange("declared cancel", f"/api/runs/{run}/cancel", many, 27 * MB)
    print("run status", app.state.store.run_status(run))
    if app.state.store.run_status(run) != "queued":
        run = app.state.store.create_run(sample(), "test")["id"]
    await exchange("no length cancel", f"/api/runs/{run}/cancel", many)
    print("run status", app.state.store.run_status(run))
    await exchange("health after", "/api/health", [b""], method="GET")


with tempfile.TemporaryDirectory() as tmp:
    key = Fernet.generate_key()
    management = Management(f"sqlite:///{tmp}/kb.db", Path(tmp) / "files", key)
    kb = management.call(
        "create", "local", {"name": "probe", "config": {"search_defaults": {"mode": "keyword"}}}
    )["id"]
    upload = f"/api/knowledge-bases/{kb}/documents"
    app = create_app(
        f"sqlite:///{tmp}/api.db",
        key,
        auth_enabled=False,
        embedded_worker=False,
        knowledge_services=KnowledgeServices(Local(management), Local(None)),
    )
    asyncio.run(probe())
    management.engine.dispose()
