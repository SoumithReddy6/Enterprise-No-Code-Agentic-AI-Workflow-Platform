"""Cheap liveness is separate; readiness bounds every dependency probe."""

import asyncio
import math
import time

from sqlalchemy import Column, Float, String, delete, func, select, text
from sqlalchemy.orm import Session

from .storage import Base, JobRecord

PROBE_SECONDS = 3.0  # Tolerate brief database latency; still fail the first unhealthy probe.
WORKER_MAX_AGE = 30.0
# database_probe's answer for a live lease: a worker is alive now. It is not a timestamp, because
# a time from the database's clock must not be compared with this host's clock.
LEASE_IS_LIVE = math.inf


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    id = Column(String(64), primary_key=True)
    last_seen = Column(Float, nullable=False, index=True)


def worker_seen(store, identifier):
    stamp = time.time()
    with Session(store.engine) as session:
        row = session.get(WorkerHeartbeat, identifier)
        if row:
            row.last_seen = stamp
        else:
            session.add(WorkerHeartbeat(id=identifier, last_seen=stamp))
        session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.last_seen < stamp - 3600))
        session.commit()


def database_probe(store):
    with store.engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        latest = connection.scalar(select(func.max(WorkerHeartbeat.last_seen)))
        live_lease = connection.scalar(
            select(JobRecord.run_id)
            .where(JobRecord.status == "running", JobRecord.lease_until > store.now_sql)
            .limit(1)
        )
    return LEASE_IS_LIVE if live_lease else latest


class Readiness:
    def __init__(self, store, services):
        self.store = store
        self.services = services
        self.pending = None

    async def database(self):
        # Never enqueue another synchronous probe while a timed-out driver is still blocked.
        if self.pending is None or self.pending.done():
            self.pending = asyncio.create_task(asyncio.to_thread(database_probe, self.store))
            self.pending.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
        latest = await asyncio.wait_for(asyncio.shield(self.pending), PROBE_SECONDS)
        return latest

    async def check(self):
        async def probe(name, call):
            try:
                result = await asyncio.wait_for(call(), PROBE_SECONDS)
                return name, {"status": "ok"}, result
            except Exception:
                return name, {"status": "unavailable"}, None

        async def python_sandbox():
            from . import sandbox

            try:
                state = await asyncio.wait_for(sandbox.status(), PROBE_SECONDS)
            except Exception:
                state = {"status": "unavailable", "reason": "probe_timeout"}
            return {
                "status": state["status"],
                "required": sandbox.required(),
                **({"reason": state["reason"]} if state.get("reason") else {}),
            }

        results, sandbox_check = await asyncio.gather(
            asyncio.gather(
                probe("database", self.database),
                probe("management", self.services.management.health),
                probe("search", self.services.index.health),
            ),
            python_sandbox(),
        )
        checks = {name: state for name, state, _ in results}
        latest = results[0][2]
        alive = latest is not None and (latest == LEASE_IS_LIVE or 0 <= time.time() - latest <= WORKER_MAX_AGE)
        checks["worker"] = {"status": "ok" if alive else "unavailable"}
        checks["python_sandbox"] = sandbox_check
        # The sandbox only runs Python tools: optional unless the deployment requires it.
        healthy = all(c["status"] == "ok" for name, c in checks.items() if c.get("required", True))
        return {"status": "ready" if healthy else "not_ready", "checks": checks}, 200 if healthy else 503
