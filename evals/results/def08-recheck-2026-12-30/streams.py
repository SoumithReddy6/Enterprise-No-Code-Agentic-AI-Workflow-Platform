"""In-process ASGI scheduling checks. The added middleware is a test fixture."""

import asyncio
import json
import tempfile
from collections import Counter
from pathlib import Path

from backend.app import observability
from backend.app.main import BodyLimitMiddleware, create_app
from cryptography.fernet import Fernet
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware

PART = b"x" * (1 << 20)


class YieldStart:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def deferred(msg):
            if msg["type"] == "http.response.start":
                await asyncio.sleep(0)
            await send(msg)

        await self.app(scope, receive, deferred)


class Pass(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        return await call_next(request)


async def exchange(app, run, delivery, declared, method="GET", delay=False):
    path = f"/api/runs/{run}/events" if method == "GET" else "/api/workflows"
    headers = [
        (b"host", b"testserver"),
        (b"content-type", b"application/json"),
        (b"accept-encoding", b"gzip"),
        (b"origin", b"http://localhost:3000"),
    ]
    if declared is not None:
        headers.append((b"content-length", str(declared).encode()))
    scope = {
        "type": "http",
        "http_version": "1.1",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "scheme": "http",
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    sent = asyncio.Event()
    reads = 0
    codes = []

    async def send(m):
        if delay:
            await asyncio.sleep(0)
        if m["type"] == "http.response.start":
            codes.append(m["status"])
        if m["type"] == "http.response.body":
            sent.set()

    async def receive():
        nonlocal reads
        if delivery == "late":
            await sent.wait()
        if delivery == "yield":
            await asyncio.sleep(0)
        reads += 1
        if reads > 28:
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": PART, "more_body": reads < 28}

    failures = []
    old = observability.journal

    def capture(**kw):
        if kw.get("event") == "http.failure":
            failures.append(kw["error_type"])

    observability.journal = capture
    error = "ok"
    try:
        await asyncio.wait_for(app(scope, receive, send), 2)
    except (RuntimeError, TimeoutError) as exc:
        error = f"{type(exc).__name__} {str(exc)[:75]}"
    finally:
        observability.journal = old
    return (tuple(codes), reads, error if not failures else "journal " + str(failures))


async def main(tmp):
    app = create_app(
        f"sqlite:///{tmp}/events.db", Fernet.generate_key(), auth_enabled=False, embedded_worker=False
    )
    w = json.loads(Path("examples/hello-workflow.json").read_text())
    store = app.state.store
    run = store.create_run(w, "hello")["id"]
    done = store.create_run(w, "hello")["id"]
    store.request_cancel(done)
    original = list(app.user_middleware)
    print("stock outer to inner", [m.cls.__name__ for m in original])
    print("stock immediate", await exchange(app, run, "now", None))
    print(
        "stock immediate, transport yields before recording",
        await exchange(app, run, "now", None, delay=True),
    )
    print("stock late", await exchange(app, run, "late", None))
    for position in range(len(original)):
        stack = [m for m in original if m.cls is not BodyLimitMiddleware]
        stack.insert(position, Middleware(BodyLimitMiddleware))
        app.user_middleware = stack
        app.middleware_stack = None
        results = Counter()
        for _ in range(3):
            for delivery in ["now", "yield", "late"]:
                for declared in [None, 1]:
                    for delay in [False, True]:
                        results[await exchange(app, run, delivery, declared, delay=delay)] += 1
        print(
            "body position",
            position,
            "queued",
            dict(results),
            "cancelled",
            await exchange(app, done, "now", None),
            "declared over",
            await exchange(app, run, "now", 27 << 20),
        )
    for extra in [YieldStart, Pass, GZipMiddleware]:
        for where in ["outside", "inside"]:
            app.user_middleware = list(original)
            app.user_middleware.insert(len(original) - (where == "outside"), Middleware(extra))
            app.middleware_stack = None
            print(
                "fixture",
                extra.__name__,
                where,
                "immediate",
                await exchange(app, run, "now", None),
                "late",
                await exchange(app, run, "late", None),
            )
    store.engine.dispose()


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(tmp))
