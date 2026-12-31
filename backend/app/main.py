"""Authenticated API. Execution jobs are persisted and claimed by Relay workers."""

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from itertools import islice
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import sandbox
from .auth import install_auth
from .compiler import locate, type_warnings, validate_workflow
from .kb_gateway import install_kb_routes
from .models import StrictModel, Workflow
from .observability import RequestJournalMiddleware, request_id
from .observability import run_id as trace_run_id
from .platform_validation import kb_errors, platform_errors
from .providers import ollama_models, supports
from .readiness import Readiness
from .registry import REGISTRY
from .setting_limits import limit_errors
from .storage import Store, WorkflowConflict, local_key
from .tool_api import install_tool_routes
from .tool_service import ToolService
from .worker import Worker

# The proxy and the document upload stop at 25 MB. This limit is higher, so that they give their own answer first.
MAX_BODY_MB = 26


class BodyLimitMiddleware:
    """Refuse a request body over the limit with 413, before a parser reads it.

    A declared length over the limit is refused on each route, without a read. The length can also be absent (a chunked
    request) or false, so the bytes are counted while a route reads them. A route that reads no body does its action:
    nothing reads a body only to measure it. When the answer has started, a 413 is no longer possible; the route then
    sees a client that went away."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit, size, started = MAX_BODY_MB * 1024 * 1024, 0, False
        refusal = HTTPException(413, f"The request is over the {MAX_BODY_MB} MB limit.")

        async def counted():
            nonlocal size
            if size <= limit:
                message = await receive()
                size += len(message.get("body", b""))
                if size <= limit:
                    return message
            await asyncio.sleep(0)  # A stream answers in another task. An answer that is ready to start goes first.
            if started:
                return {"type": "http.disconnect"}
            raise refusal  # FastAPI lets an HTTPException from a middleware through as the response.

        async def noted(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        declared = dict(scope["headers"]).get(b"content-length", b"")
        # Zeros before the number do not count. int() refuses a text of thousands of digits, so a length of 19 digits or
        # more is not converted.
        digits = declared.lstrip(b"0")
        if declared.isdigit() and (len(digits) > 18 or int(digits or b"0") > limit):
            return await JSONResponse({"detail": refusal.detail}, status_code=413)(scope, receive, send)
        await self.app(scope, counted, noted)


class RunPage(JSONResponse):
    """A saved run can hold NaN or Infinity. JSON has neither, so the page shows null; the saved run does not change."""

    def render(self, content: Any) -> bytes:
        try:
            return super().render(content)
        except ValueError:
            return super().render(json.loads(json.dumps(content), parse_constant=lambda name: None))


class RunRequest(StrictModel):
    workflow: Workflow
    message: str = Field(default="", max_length=20000)


class ApprovalDecision(StrictModel):
    approval_id: str = Field(min_length=1, max_length=64)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    choice: StrictBool | None = None


class WorkflowUpdate(Workflow):
    updated_at: str | None = Field(default=None, max_length=64)


class ModelRequest(StrictModel):
    provider: Literal["openai", "claude", "ollama"]
    model: str = Field(min_length=1, max_length=100, pattern=r"^\S+$")
    credential_id: str = Field(default="", max_length=128)


class ModelUpdate(StrictModel):
    enabled: bool


class CredentialRequest(StrictModel):
    provider: Literal["openai", "claude"] = "openai"
    name: str = Field(min_length=1, max_length=120)
    secret: str = Field(min_length=1, max_length=4000)


def create_app(
    database_url=None, encryption_key=None, auth_enabled=True, embedded_worker=None, knowledge_services=None
):
    sandbox.required()  # An invalid PYTHON_SANDBOX_REQUIRED fails at startup, not at the first readiness poll.
    directory = Path(os.environ.get("DATA_DIR", ".data"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = Store(
        database_url or os.environ.get("DATABASE_URL", f"sqlite:///{directory}/workflows.db"),
        encryption_key or local_key(directory),
    )
    if embedded_worker is None:
        embedded_worker = os.environ.get("RELAY_EMBEDDED_WORKER", "true").lower() == "true"

    @asynccontextmanager
    async def lifespan(app):
        worker = asyncio.create_task(Worker(store).serve()) if embedded_worker else None
        try:
            yield
        finally:
            if worker:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            store.engine.dispose()

    app = FastAPI(title="Relay Workflow API", version="0.2.0", lifespan=lifespan)
    app.state.store = store
    app.add_middleware(BodyLimitMiddleware)  # Added first, so it is the innermost: its refusal is journaled too.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver", "backend"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestJournalMiddleware)
    auth = install_auth(app, store, enabled=auth_enabled)
    tenant = auth.tenant
    app.state.tools = ToolService(store)
    install_tool_routes(app, app.state.tools, tenant)
    install_kb_routes(app, store, tenant, knowledge_services)
    app.state.readiness = Readiness(store, app.state.knowledge_services)

    async def submission_errors(workflow, tenant_id, checkpoints=None, dependencies=None):
        # Validation is CPU work; on the event loop it would stop every other request and, with the
        # embedded worker, its heartbeat (DEF-03). It reads the workflow only.
        return (
            await asyncio.to_thread(validate_workflow, workflow)
            + store.model_errors(workflow, tenant_id)
            + platform_errors(store, workflow, tenant_id)
            + await kb_errors(app.state.knowledge_services, workflow, tenant_id, checkpoints, dependencies)
            + await sandbox.preflight_errors(workflow)
        )

    @app.exception_handler(RequestValidationError)
    async def safe_validation_error(request, exc):
        return JSONResponse(
            status_code=422,
            content={"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]},
        )

    def safe_draft(workflow):
        if any(edge.kind == "store" for edge in workflow.edges) or any(
            node.type.startswith("vector_") for node in workflow.nodes
        ):
            raise HTTPException(
                422,
                "This workflow used the retired VectorDB nodes. Create a named knowledge base and reconnect a Retrieve node before importing or replaying it.",
            )
        for node in workflow.nodes:
            definition = REGISTRY.get(node.type)
            if not definition or set(node.config) - set(definition.config_model.model_fields):
                raise HTTPException(
                    422, "Unknown node configuration. Credentials must be stored separately and referenced by ID."
                )
        # Upper limits only (DEF-08): a draft with a missing, empty or unfinished setting must save.
        if errors := list(islice((error for node in workflow.nodes for error in limit_errors(node)), 20)):
            raise HTTPException(422, errors)
        return workflow.model_dump(mode="json")

    def fetch_run(id, tenant_id):
        try:
            return store.run(id, tenant_id)
        except KeyError:
            raise HTTPException(404, "Run not found") from None

    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "mode": "authenticated-workspaces" if auth_enabled else "test-local",
            "durable_execution": True,
        }

    @app.get("/api/ready")
    async def ready():
        body, status = await app.state.readiness.check()
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    @app.get("/api/operator/metrics")
    def operator_metrics(hours: int = Query(default=168, ge=1, le=2160), operator=Depends(auth.operator)):
        from .operator_metrics import metrics

        return JSONResponse(metrics(store, hours), headers={"Cache-Control": "no-store"})

    @app.get("/api/nodes")
    async def nodes(tenant_id: str = Depends(tenant)):
        return [n.public() for n in REGISTRY.values()]

    @app.get("/api/providers/ollama/models")
    async def models(tenant_id: str = Depends(tenant)):
        # The chat-model picker must not offer embedding-only models.
        discovery = await ollama_models()
        return {**discovery, "models": [m for m in discovery["models"] if supports(m, "completion")]}

    @app.post("/api/validate")
    async def validate(workflow: Workflow, tenant_id: str = Depends(tenant)):
        from .provenance import decision_warnings

        errors = await submission_errors(workflow, tenant_id)
        warnings = await asyncio.to_thread(lambda: type_warnings(workflow) + decision_warnings(workflow))
        # issues/warning_issues carry the node each message concerns, so the editor can name
        # and highlight it; errors/warnings keep their original text for existing readers.
        return {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "issues": locate(errors, workflow),
            "warning_issues": locate(warnings, workflow),
            "workflow": workflow.model_dump(mode="json"),
        }

    @app.get("/api/workflows")
    async def workflows(tenant_id: str = Depends(tenant)):
        return store.workflows(tenant_id)

    @app.post("/api/workflows", status_code=201)
    async def save(workflow: Workflow, tenant_id: str = Depends(tenant)):
        return store.save_workflow(safe_draft(workflow), tenant_id=tenant_id)

    @app.get("/api/workflows/{id}")
    async def workflow(id: str, tenant_id: str = Depends(tenant)):
        try:
            return store.workflow(id, tenant_id)
        except KeyError:
            raise HTTPException(404, "Workflow not found") from None

    @app.put("/api/workflows/{id}")
    async def update(id: str, workflow: WorkflowUpdate, tenant_id: str = Depends(tenant)):
        document = Workflow.model_validate(workflow.model_dump(exclude={"updated_at"}))
        try:
            return store.save_workflow(safe_draft(document), id, tenant_id, workflow.updated_at)
        except KeyError:
            raise HTTPException(404, "Workflow not found") from None
        except WorkflowConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc), "current": exc.current})

    @app.get("/api/models")
    async def allowed_models(tenant_id: str = Depends(tenant)):
        return store.models(tenant_id)

    @app.post("/api/models", status_code=201)
    async def allow_model(body: ModelRequest, tenant_id: str = Depends(tenant)):
        try:
            return store.allow_model(**body.model_dump(), tenant_id=tenant_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.put("/api/models/{id}")
    async def update_model(id: str, body: ModelUpdate, tenant_id: str = Depends(tenant)):
        try:
            return store.set_model_enabled(id, body.enabled, tenant_id)
        except KeyError:
            raise HTTPException(404, "Model not found") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/api/credentials")
    async def credentials(tenant_id: str = Depends(tenant)):
        return store.credentials(tenant_id)

    @app.post("/api/credentials", status_code=201)
    async def credential(body: CredentialRequest, tenant_id: str = Depends(tenant)):
        return store.credential(body.name, body.secret, tenant_id, body.provider)

    @app.get("/api/runs")
    async def runs(tenant_id: str = Depends(tenant)):
        return store.runs(tenant_id)

    @app.get("/api/runs/page")
    async def runs_page(
        cursor: str | None = None, limit: int = Query(default=100, ge=1, le=100), tenant_id: str = Depends(tenant)
    ):
        try:
            return store.runs_page(tenant_id, cursor, limit)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/runs", status_code=201)
    async def start(body: RunRequest, tenant_id: str = Depends(tenant)):
        errors = await submission_errors(body.workflow, tenant_id)
        if errors:
            raise HTTPException(422, detail=errors)
        run = store.create_run(
            body.workflow.model_dump(mode="json"),
            body.message,
            tenant_id,
            request_id=request_id.get(),
            approval_required=auth_enabled,
        )
        trace_run_id.set(run["id"])
        return {"id": run["id"], "status": "queued"}

    @app.get("/api/runs/{id}", response_class=RunPage)
    async def run(id: str, tenant_id: str = Depends(tenant)):
        return fetch_run(id, tenant_id)

    @app.post("/api/runs/{id}/approve")
    def approve(id: str, body: ApprovalDecision, tenant_id: str = Depends(tenant)):
        return approval_decision(id, body, tenant_id, "approve")

    @app.post("/api/runs/{id}/reject")
    def reject(id: str, body: ApprovalDecision, tenant_id: str = Depends(tenant)):
        return approval_decision(id, body, tenant_id, "reject")

    def approval_decision(id, body, tenant_id, action):
        from .approvals import decide

        try:
            return decide(store, id, tenant_id, body.approval_id, body.digest, action, body.choice)
        except KeyError:
            raise HTTPException(404, "Approval not found") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/runs/{id}/cancel")
    async def cancel(id: str, tenant_id: str = Depends(tenant)):
        fetch_run(id, tenant_id)
        store.request_cancel(id, tenant_id)
        # A live worker learns of the cancel at its next heartbeat, at most about lease/3 away.
        deadline = time.monotonic() + store.lease_seconds / 3 + 1
        while (status := store.run_status(id, tenant_id)) in ("queued", "running") and time.monotonic() < deadline:
            await asyncio.sleep(0.25)
        return {"status": status}

    @app.post("/api/runs/{id}/resume", status_code=202)
    async def resume(id: str, tenant_id: str = Depends(tenant)):
        previous = fetch_run(id, tenant_id)
        if not previous["workflow"]["nodes"]:  # A submitted workflow has a node: this run has a damaged document.
            raise HTTPException(409, previous["error"])
        workflow = Workflow.model_validate(previous["workflow"])
        errors = (
            store.model_errors(workflow, tenant_id)
            + platform_errors(store, workflow, tenant_id)
            + await kb_errors(
                app.state.knowledge_services,
                workflow,
                tenant_id,
                previous.get("checkpoints"),
                previous.get("vector_dependencies"),
                previous.get("loop_progress"),
            )
            + await sandbox.preflight_errors(workflow)
        )
        if errors:
            raise HTTPException(422, detail=errors)
        try:
            run = store.resume_run(id, tenant_id)
            return {"id": run["id"], "status": run["status"]}
        except KeyError:
            raise HTTPException(404, "Run not found") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.get("/api/runs/{id}/events")
    async def events(id: str, request: Request, tenant_id: str = Depends(tenant)):
        try:
            store.run_status(id, tenant_id)
        except KeyError:
            raise HTTPException(404, "Run not found") from None
        try:
            cursor = int(request.headers.get("last-event-id", "-1"))
            if cursor < -1 or cursor > 2**63 - 1:
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "Invalid event cursor") from None

        async def stream():
            nonlocal cursor
            while True:
                # A revoked/expired session must not keep an existing stream authorized.
                try:
                    auth.tenant(request)
                except HTTPException:
                    yield 'event: done\ndata: {"status":"unauthorized"}\n\n'
                    break
                status = store.run_status(id, tenant_id)
                batch = store.run_events(id, tenant_id, after=cursor, limit=200)
                for event in batch:
                    yield f"id: {event['seq']}\nevent: node\ndata: {json.dumps(event)}\n\n"
                    cursor = event["seq"]
                if len(batch) == 200:
                    continue
                if status not in ("queued", "running"):
                    yield f"event: done\ndata: {json.dumps({'status': status})}\n\n"
                    break
                yield ": heartbeat\n\n"
                await asyncio.sleep(0.15)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    return app
