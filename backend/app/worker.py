"""Separate worker with renewable leases and durable per-node results."""

import asyncio
import contextlib
import json
import logging
import os
import random
import signal
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from . import approvals
from .accounting_state import (
    LEGACY_APPROVED_WRITE,
    AccountingDurability,
    AccountingPublications,
    AccountingUnavailable,
    accounting_trusted,
)
from .agent_memory import MemoryService
from .compiler import compile_workflow
from .execution_policy import ExecutionIdentity, PersistedNodeCancellation
from .kb_gateway import KnowledgeServices
from .models import Node, Workflow
from .platform_validation import kb_errors, platform_errors
from .storage import Store, integer_setting, local_key, new_id
from .tool_service import CONFIGS, ToolService, UncertainWriteError, WriteNotSent, WriteReplayMismatch, is_write

RUN_TIMEOUT_SECONDS = 120
# Seconds between two polls. The wait doubles while the queue is empty.
FIRST_IDLE_SECONDS, MAX_IDLE_SECONDS = 0.1, 2.0
from .observability import journal, request_id, run_id, tenant_id


def run_truncation(workflow: Workflow, values: dict[str, Any]) -> dict[str, Any]:
    """Fold every node's incompleteness into the run's verdict, with one cause per node.

    Agents report it in grounding, loops in summary; both are outputs, so values restored
    from checkpoints on resume report it too. Other nodes report it under TRUNCATION_KEY:
    beside their outputs when a tool capped its result, or as their only value when the
    node recovered from an exhausted action budget. truncation_causes lists each with its
    node, kind (loop, agent, tool or budget), source and reason, so a reader can see what
    was skipped and why. A confirmed cause anywhere outranks unverifiable legacy
    completeness elsewhere.
    """
    from .execution_policy import TRUNCATION_KEY

    causes: list[dict[str, Any]] = []
    loops = {n.id for n in workflow.nodes if n.type == "for_each"}
    repeats = {n.id for n in workflow.nodes if n.type == "repeat"}
    for node_id, outputs in values.items():
        found: list[tuple[str, Any, str]] = []
        # A Repeat that returned gives one cause, from its summary; its _truncation is kept for
        # the restore check only. A Repeat recovered from a budget failure holds only
        # _truncation and is read as any recovered node: one budget cause.
        summarized = node_id in loops or (node_id in repeats and "summary" in outputs)
        if summarized:
            found.append(("loop", json.loads(outputs.get("summary") or "{}"), "A loop did not run every item."))
        elif node_id not in repeats:
            found.append(("agent", json.loads(outputs.get("grounding") or "{}"), "Agent work was incomplete."))
        if outputs.get(TRUNCATION_KEY) and not (node_id in repeats and summarized):
            found.append(
                (
                    "budget" if set(outputs) == {TRUNCATION_KEY} else "tool",
                    outputs[TRUNCATION_KEY],
                    "A tool returned incomplete results.",
                )
            )
        for kind, metadata, default in found:
            if metadata.get("truncated"):
                causes.append(
                    {
                        "node_id": node_id,
                        "kind": kind,
                        "source": metadata.get("truncation_source") or "confirmed",
                        "reason": str(metadata.get("truncation_reason") or default)[:1000],
                    }
                )
    reasons = [cause["reason"] for cause in causes]
    sources = {cause["source"] for cause in causes}
    return {
        "truncated": bool(causes),
        "truncation_reason": "; ".join(dict.fromkeys(reasons)),
        "truncation_source": "confirmed" if "confirmed" in sources else next(iter(sources), ""),
        "truncation_causes": causes,
    }


def release_failed(id: str, exc: Exception) -> None:
    """Say that a run was not given back. A stop must still finish, and the run waits for its lease."""
    journal(event="run.release_failure", run_id=id, error_type=type(exc).__name__)


def lease_lost(id: str) -> None:
    """Say that this worker did not end the run: its lease was over, so the fence refused the write."""
    journal(event="job.lease_lost", run_id=id)


class Worker:
    def __init__(self, store: Store, concurrency: int | None = None) -> None:
        self.store = store
        self.owner = new_id()
        self.concurrency = integer_setting("RELAY_WORKER_SLOTS", 4, 1, 64) if concurrency is None else concurrency
        self.tools = ToolService(store)
        self.memory = MemoryService(store)
        self.kbs = KnowledgeServices()

    async def execute(self, run: dict[str, Any]) -> None:
        tokens = [
            (request_id, request_id.set(run.get("request_id"))),
            (run_id, run_id.set(run["id"])),
            (tenant_id, tenant_id.set(run.get("tenant_id"))),
        ]
        try:
            return await self._execute(run)
        finally:
            for var, token in reversed(tokens):
                var.reset(token)

    async def _execute(self, run: dict[str, Any]) -> None:
        id = run["id"]
        owner = run.get("_claim_owner", self.owner)
        started = time.perf_counter()
        journal(
            event="run.start",
            run_id=id,
            tenant=run.get("tenant_id"),
            workflow=run["workflow"].get("name"),
            nodes=len(run["workflow"].get("nodes", [])),
            resumed=bool(run.get("checkpoints")),
        )
        # Trust is decided at claim, inside graph_run, so a malformed snapshot fails the run.
        durability = AccountingDurability(False)
        accounting = AccountingPublications(durability)

        async def commit(write: Callable[[dict[str, Any] | None], bool]) -> bool:
            # One commit at a time, each saving the newest publication. Spend that arrives
            # while it runs stays pending until a snapshot containing it is confirmed.
            async with accounting.lock:
                generation, snapshot = accounting.newest()
                saved = await asyncio.to_thread(write, snapshot)
                if saved is True and generation is not None:
                    durability.acknowledge(generation)
                return saved

        async def committed(write: Callable[[dict[str, Any] | None], bool]) -> tuple[bool, bool]:
            # The commit owns the lock until its thread finishes, so a cancelled caller still
            # waits for it: the next commit can never overtake it. Returns (result, cancelled).
            task = asyncio.create_task(commit(write))
            cancelled = False
            while True:
                try:
                    return await asyncio.shield(task), cancelled
                except asyncio.CancelledError:
                    if task.cancelled():
                        raise
                    cancelled = True

        async def persist_accounting(snapshot: dict[str, Any]) -> bool:
            accounting.update(snapshot)
            saved, cancelled = await committed(lambda newest: self.store.reserve_accounting(id, owner, newest))
            if cancelled:
                raise asyncio.CancelledError()
            return saved

        # Platform work this attempt performed: a request sent now, or the stored result of
        # a write this run already sent. Neither is charged here. The policy reads it to tell
        # a token refusal after work (an approved write sent against its earlier
        # reservation) from one before any work.
        work = {"count": 0}

        def did_work() -> None:
            work["count"] += 1

        async def action_settled(invocation: str) -> bool:
            return await asyncio.to_thread(self.store.completed_action, id, invocation) is not None

        async def persist_spend(snapshot: dict[str, Any]) -> bool:
            accounting.update(snapshot)
            saved, cancelled = await committed(lambda newest: self.store.record_accounting(id, owner, newest))
            if cancelled:
                raise asyncio.CancelledError()
            return saved

        async def emit(event: dict[str, Any]) -> None:
            # The event keeps its own body; it commits with the newest published spend, and
            # only that publication's generation is acknowledged.
            persisted, cancelled = await committed(
                lambda newest: self.store.worker_event(id, owner, event, accounting=newest)
            )
            if not persisted:
                raise asyncio.CancelledError()
            if event.get("node_id") and event["status"] != "running":
                journal(
                    event="node." + event["status"],
                    run_id=id,
                    node_id=event["node_id"],
                    transient=event.get("transient", False),
                    cached=event.get("cached", False),
                    duration_ms=event.get("duration_ms"),
                    usage=event.get("usage"),
                    error=event.get("error"),
                )
            if cancelled:
                if event.get("node_id") and event["status"] in ("success", "failed", "cancelled", "paused"):
                    # A confirmed commit of this invocation's outcome: its catcher must not
                    # report it again, while its parents still report their own usage. A
                    # root node's invocation is its node id.
                    raise PersistedNodeCancellation(event.get("invocation_id") or event["node_id"])
                raise asyncio.CancelledError()

        async def graph_run() -> dict[str, Any]:
            workflow = Workflow.model_validate(run["workflow"])
            tenant_id = self.store.run_tenant(id, owner)
            self.store.check_resume_writes(run)
            durability.trusted = accounting_trusted(run)
            # Before any node runs: an older run cannot send an approved write it has not
            # started, since its past spend cannot be verified. The approval record decides,
            # not the run status, which approval already changed to queued.
            if not durability.trusted and approvals.has_unstarted_approved_write(self.store, id, tenant_id):
                raise AccountingUnavailable(LEGACY_APPROVED_WRITE)
            from . import sandbox

            # Checked again here: Docker may have stopped after the run was submitted.
            errors = (
                self.store.model_errors(workflow, tenant_id)
                + platform_errors(self.store, workflow, tenant_id)
                + await kb_errors(
                    self.kbs,
                    workflow,
                    tenant_id,
                    run.get("checkpoints"),
                    run.get("vector_dependencies"),
                    run.get("loop_progress"),
                )
                + await sandbox.preflight_errors(workflow, fresh=True)
            )
            if errors:
                raise ValueError("; ".join(errors))
            resolver = lambda credential_id: self.store.resolve_run_credential(id, owner, credential_id)

            async def platform_resolver(action: str, *args: Any) -> Any:
                tenant = self.store.run_tenant(id, owner)
                try:
                    if action in ("review", "checked_review"):
                        from .request_safety import UnsafeExecutionError

                        try:
                            if action == "checked_review":
                                return approvals.checked_review(self.store, id, owner, *args)
                            kind, payload, identity = args
                            confirmed = approvals.consume_review(
                                self.store, id, owner, identity.invocation_id + ":review:" + kind, kind, payload
                            )
                            if confirmed is None:
                                raise approvals.ReviewPause(identity, kind, payload)
                            return confirmed
                        except ValueError as exc:
                            raise UnsafeExecutionError(str(exc)) from None
                    if action == "common_reply":
                        from .common_replies import common_reply_scope, lookup_common_reply

                        message, config = args
                        scope = common_reply_scope(tenant, run["workflow"], config)
                        return lookup_common_reply(message, config), scope
                    if action == "tool":
                        node_type, settings, input_text, identity = args
                        from .agent_runtime import open_frames

                        frames = open_frames()
                        if not isinstance(identity, ExecutionIdentity):
                            raise ValueError("Tool execution requires a typed execution identity.")
                        checkpoint_owner = identity.checkpoint_owner
                        # One of the tool configuration models; each node type reads its own fields.
                        config = cast(Any, CONFIGS[node_type]).model_validate(settings)
                        self.tools.check(config, tenant)
                        write = is_write(node_type, config)

                        def prepare_write() -> dict[str, Any]:
                            # Building and checking the request sends nothing, so a failure here
                            # is an ordinary error, not an outcome to reconcile.
                            try:
                                prepared: dict[str, Any] = self.tools.prepare(node_type, settings, input_text, tenant)
                                return prepared
                            except ValueError as exc:
                                raise WriteNotSent(str(exc)) from None

                        if node_type == "tool_jira" and not write:
                            from .tool_service import jira_items

                            prepared = self.tools.prepare(node_type, settings, input_text, tenant)
                            did_work()
                            text = await self.tools.execute_prepared(prepared, tenant)
                            return {
                                "text": text,
                                **jira_items(text, config.operation, prepared["connection"]["endpoint"]),
                            }
                        invocation = identity.invocation_id
                        node_id = identity.node_id
                        required = write and (
                            config.approval if config.approval is not None else run.get("approval_required", True)
                        )
                        if required:
                            saved = approvals.resolve(self.store, id, owner, invocation)
                            if saved is None:
                                raise approvals.ApprovalPause(node_id, checkpoint_owner, invocation, prepare_write())
                            if saved["kind"] != "write":
                                raise ValueError("This approval is not an external write.")
                            candidate = prepare_write()
                            if (
                                candidate["payload"] != saved["prepared"]["payload"]
                                or candidate["connection_id"] != saved["prepared"]["connection_id"]
                            ):
                                raise ValueError(
                                    "The resumed action differs from the reviewed request. Start a new run."
                                )
                            if saved["status"] == "completed":
                                did_work()
                                return saved["result"]
                            self.tools.validate_prepared(saved["prepared"], tenant)
                            approvals.begin(self.store, id, owner, saved["id"])
                            did_work()
                            try:
                                result = await self.tools.execute_prepared(saved["prepared"], tenant)
                                approvals.complete(self.store, id, owner, saved["id"], result, frames=frames)
                                return result
                            except Exception:
                                raise UncertainWriteError(
                                    "Approved write outcome is uncertain; reconciliation is required before another attempt."
                                ) from None
                        # Intent is recorded per action, not per node, so one completed
                        # write does not leave a sibling action looking unresolved.
                        marker = invocation if write else checkpoint_owner
                        sent_digest = None
                        if write:

                            def request_digest() -> str | None:
                                # Python has no prepared request, so nothing to compare.
                                if node_type == "tool_python":
                                    return None
                                prepared = prepare_write()
                                return approvals.digest(
                                    {"payload": prepared["payload"], "connection_id": prepared["connection_id"]}
                                )

                            done = self.store.completed_write(id, marker)
                            if done is not None:
                                stored, stored_digest = done
                                if stored_digest is not None and request_digest() != stored_digest:
                                    raise WriteReplayMismatch(
                                        "The resumed action differs from the request that was already sent. Start a new run."
                                    )
                                did_work()
                                return stored  # Already sent; never send again.
                            # Check the request before marking: a refusal here sends nothing, and
                            # only the send itself can leave an outcome unknown.
                            if node_type == "tool_python":
                                prepare_write()
                            else:
                                sent_digest = request_digest()
                            self.store.mark_write(id, owner, marker)
                        did_work()
                        try:
                            result = await self.tools.execute(node_type, settings, input_text, tenant)
                        except Exception:
                            if write:
                                raise UncertainWriteError(
                                    "External write outcome is uncertain; reconciliation is required before trying again. Check the remote system."
                                ) from None
                            raise
                        if write:
                            optional: dict[str, Any] = {
                                **({"frames": frames} if frames else {}),
                                **({"payload_sha256": sent_digest} if sent_digest else {}),
                            }
                            self.store.settle_write(id, owner, marker, result, **optional)
                        return result
                    if action == "kb_retrieve":
                        did_work()
                        return await self.kbs.retrieve(*args, tenant)  # type: ignore[call-arg]  # the platform call passes the leading arguments
                    if action == "verify_vector_sources":
                        return await self.kbs.verify(args[0], tenant)
                    if action == "record_vector_sources":
                        checkpoint_owner, sources = args
                        return self.store.record_vector_dependencies(
                            id, owner, checkpoint_owner, await self.kbs.verify(sources, tenant)
                        )
                    if action == "memory_read":
                        return self.memory.read(*args, tenant)  # type: ignore[call-arg]  # the platform call passes the leading arguments
                    if action == "memory_write":
                        return self.memory.write(*args, tenant)  # type: ignore[call-arg]  # the platform call passes the leading arguments
                except KeyError:
                    raise ValueError("Platform resource is unavailable in this workspace.") from None
                raise ValueError("Unsupported platform operation.")

            async def validate_cached(node: Node, outputs: dict[str, Any]) -> None:
                results = outputs.get("results")
                if isinstance(results, dict) and results.get("unavailable"):
                    raise ValueError(results["unavailable"])
                # With progress, a restored Response also checks the reused loop items behind its
                # text: when it was saved after a loop resume, it lists none of their sources.
                issues = await kb_errors(
                    self.kbs,
                    workflow,
                    self.store.run_tenant(id, owner),
                    {node.id: outputs},
                    run.get("vector_dependencies"),
                    run.get("loop_progress"),
                )
                if issues:
                    raise ValueError("; ".join(issues))

            graph = compile_workflow(
                workflow,
                resolver,
                emit,
                run["message"],
                completed=run.get("checkpoints", {}),
                authorize_model=lambda config: self.store.authorize_run_model(id, owner, config),
                validate_cached=validate_cached,
                platform_resolver=platform_resolver,
                citation_counter=run.get("citation_counter", 0),
                agent_frames=run.get("agent_frames", {}),
                loop_progress=run.get("loop_progress", {}),
                accounting=run.get("accounting", {}),
                accounting_sink=accounting,
                persist_accounting=persist_accounting,
                persist_spend=persist_spend,
                action_settled=action_settled,
                platform_work=work,
                saved_dependencies=run.get("vector_dependencies"),
                run_id=id,
                tenant_id=tenant_id,
                durability=durability,
            ).graph
            result = await graph.ainvoke({"values": {}}, {"recursion_limit": 150})
            answers = [n.id for n in workflow.nodes if n.type == "response" and n.id in result["values"]]
            for response_id in answers:
                # A Response recovered under on_error continue holds no text; that is not an answer.
                if "text" not in result["values"][response_id]:
                    raise ValueError(f"{response_id}: the Response produced no answer.")
            return {
                "output": "\n\n".join(result["values"][n]["text"] for n in answers),
                **run_truncation(workflow, result["values"]),
            }

        async def bounded_run() -> dict[str, Any]:
            # The deadline covers knowledge-service preflight as well as graph execution.
            async with asyncio.timeout(RUN_TIMEOUT_SECONDS):
                try:
                    return await graph_run()
                except PersistedNodeCancellation:
                    raise asyncio.CancelledError() from None

        # A third of the lease: one missed heartbeat leaves two more before the lease ends.
        interval = max(0.2, self.store.lease_seconds / 3)
        task = asyncio.create_task(bounded_run())
        try:
            while not task.done():
                # The new deadline counts from the start of the heartbeat, so the interval does too:
                # after a heartbeat that waited for a lock, the next one is due sooner or at once.
                beat_started = time.monotonic()
                state = await asyncio.to_thread(self.store.heartbeat, id, owner)
                if state is None or state is True:  # The lease is lost, or a cancel was requested.
                    task.cancel()
                    break
                due = beat_started + interval * random.uniform(0.9, 1.1)
                await asyncio.wait({task}, timeout=max(0.0, due - time.monotonic()))
            output = await task
            if not self.store.finish_run(id, owner, "success", **output):
                lease_lost(id)
                return
            journal(event="run.finish", run_id=id, status="success", seconds=round(time.perf_counter() - started, 3))
        except approvals.ApprovalPause as exc:
            try:
                # The frame commits with the newest published spend, not the older database copy.
                async with accounting.lock:
                    generation, frozen = accounting.newest()
                    approvals.pause(self.store, id, owner, exc, accounting=frozen)
                assert generation is not None  # pause refuses a missing snapshot
                durability.acknowledge(generation)
                journal(event="run.awaiting_approval", run_id=id)
            except Exception as pause_error:
                cancelled = self.store.cancel_requested(id, owner)
                error = (
                    ""
                    if cancelled
                    else str(pause_error)
                    if isinstance(pause_error, AccountingUnavailable)
                    else "Unable to persist approval request."
                )
                written = self.store.finish_run(id, owner, "cancelled" if cancelled else "failed", error=error)
                journal(event="approval.pause_failure", run_id=id, error_type=type(pause_error).__name__)
                if not written:
                    lease_lost(id)
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            try:
                cancelled = self.store.cancel_requested(id, owner)  # Also True without the lease.
                if cancelled:
                    written = self.store.finish_run(id, owner, "cancelled")
                else:
                    written = self.store.release(id, owner)
            except Exception as exc:
                release_failed(id, exc)
                return
            if not written:
                lease_lost(id)
                return
            journal(
                event="run.finish",
                run_id=id,
                status="cancelled" if cancelled else "released",
                seconds=round(time.perf_counter() - started, 3),
            )
        except Exception as exc:
            error = (
                f"Run timed out after {RUN_TIMEOUT_SECONDS} seconds."
                if isinstance(exc, TimeoutError)
                else str(exc)
                if isinstance(exc, ValueError)
                else "Run failed unexpectedly."
            )
            journal(event="run.failure", error_type=type(exc).__name__)
            if not self.store.finish_run(id, owner, "failed", error=error):
                lease_lost(id)
                return
            journal(
                event="run.finish",
                run_id=id,
                status="failed",
                error=error,
                seconds=round(time.perf_counter() - started, 3),
            )
        finally:
            if not task.done():  # DEF-09: every exit path stops the graph task.
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def _claim(self, owner: str) -> dict[str, Any] | None:
        """Claim a run. A stop cannot interrupt the claim in its thread, so it gives the run back."""
        claim = asyncio.create_task(asyncio.to_thread(self.store.claim_next, owner))
        try:
            return await asyncio.shield(claim)
        except asyncio.CancelledError:
            try:
                job = await claim
            except Exception as exc:
                journal(event="worker.poll_failure", worker_id=self.owner, error_type=type(exc).__name__)
                job = None
            if job:
                try:
                    if not await asyncio.to_thread(self.store.release, job["id"], owner):
                        lease_lost(job["id"])
                except Exception as exc:
                    release_failed(job["id"], exc)
            raise

    async def serve(self) -> None:
        active: set[asyncio.Task[None]] = set()
        last_seen: float = 0
        idle = FIRST_IDLE_SECONDS
        try:
            while True:
                for task in list(active):
                    if task.done():
                        active.remove(task)
                        try:
                            task.result()
                        except asyncio.CancelledError:
                            pass
                        except Exception as exc:
                            journal(event="worker.execution_failure", error_type=type(exc).__name__)
                wait = FIRST_IDLE_SECONDS  # With every slot in use, look soon for a run that ended.
                try:
                    if time.monotonic() - last_seen >= 5:
                        await asyncio.to_thread(self.store.worker_seen, self.owner)
                        try:
                            await asyncio.to_thread(approvals.expire_pending, self.store)
                        except Exception as exc:  # A review that cannot expire must not stop the claims.
                            journal(event="approval.sweep_failure", worker_id=self.owner, error_type=type(exc).__name__)
                        last_seen = time.monotonic()
                    while len(active) < self.concurrency:
                        claim_owner = new_id()
                        job = await self._claim(claim_owner)
                        if not job:
                            wait, idle = idle, min(2 * idle, MAX_IDLE_SECONDS)
                            break
                        idle = FIRST_IDLE_SECONDS
                        job["_claim_owner"] = claim_owner
                        active.add(asyncio.create_task(self.execute(job)))
                except Exception as exc:
                    journal(event="worker.poll_failure", worker_id=self.owner, error_type=type(exc).__name__)
                    await asyncio.sleep(1)
                await asyncio.sleep(wait)
        finally:
            for task in active:
                task.cancel()
            for result in await asyncio.gather(*active, return_exceptions=True):
                if isinstance(result, Exception):
                    journal(event="worker.execution_failure", error_type=type(result).__name__)


async def serve_until_stopped(worker: Worker) -> None:
    """Serve until SIGTERM or SIGINT, then give the runs back to the queue and return."""
    serving = asyncio.create_task(worker.serve())

    def stop() -> None:
        if not serving.cancelling():  # A second signal must not interrupt the release.
            serving.cancel()

    loop = asyncio.get_running_loop()
    signals = (signal.SIGTERM, signal.SIGINT)
    for number in signals:
        loop.add_signal_handler(number, stop)
    try:
        with contextlib.suppress(asyncio.CancelledError):
            await serving
    finally:
        for number in signals:
            loop.remove_signal_handler(number)


async def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(message)s")  # JSON lines from relay.run; plain text elsewhere.
    path = Path(os.environ.get("DATA_DIR", ".data"))
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    store = Store(os.environ.get("DATABASE_URL", f"sqlite:///{path}/workflows.db"), local_key(path))
    try:
        worker = Worker(store)
        print(f"Relay durable worker started ({worker.concurrency} slots).", flush=True)
        await serve_until_stopped(worker)
    finally:
        store.engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
