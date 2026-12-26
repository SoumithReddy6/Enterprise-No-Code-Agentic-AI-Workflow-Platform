"""W06 re-check fix: heartbeats that wait, one case at a time.

Run from the repository root: PYTHONPATH=. python evals/results/w06-2026-12-21/recheck-fix/waits.py
RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL. Output: waits.txt (no external call).
Part 1 delays a heartbeat with a real lock. Part 2 delays it before its statement, with no lock.
"""
import asyncio, pathlib, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from backend.app.main import create_app
from backend.tests.test_lease_clock import Store, database, database_clock, lease_until, sample
from backend.tests.test_worker_supervision import HeldTool

LEASE = 3


def lock(store, session, kind, id):
    if kind == 'reader':
        session.execute(text('BEGIN')); session.execute(text('SELECT lease_until FROM execution_jobs')).all()
    elif kind == 'update': assert store._fence(session, id, 'A')
    else: session.execute(text('SELECT run_id FROM execution_jobs WHERE run_id=:id FOR UPDATE'), {'id': id}).all()


def locked(database_kind, kind, wait, end):
    with tempfile.TemporaryDirectory() as d, database(database_kind, pathlib.Path(d)) as url:
        store = Store(url, Fernet.generate_key())
        id = store.create_run(sample(), 'go')['id']
        assert store.claim_next('A', LEASE)
        with ThreadPoolExecutor(1) as pool, Session(store.engine) as blocker:
            lock(store, blocker, kind, id)
            called = time.monotonic()
            renewal = pool.submit(store.heartbeat, id, 'A', LEASE)
            time.sleep(wait); assert not renewal.done(), 'not blocked'
            getattr(blocker, end)()
            answer = renewal.result(timeout=10)
            took = time.monotonic() - called
        left = lease_until(store, id) - database_clock(store)
        taken = store.claim_next('B') is not None
        store.engine.dispose()
    due = 'stops' if answer is None else f'next heartbeat in {max(0, LEASE / 3 - took):.1f} s'
    print(f'{database_kind:8} {kind:6} blocker, wait {wait} s, {end:8} -> {answer!s:5} deadline in {left:5.2f} s, B claims at once: {taken!s:5} worker: {due}', flush=True)


async def slow_call(client, monkeypatch):
    """The second heartbeat reaches the database 5.5 s late, for example on a slow connection."""
    client.app.state.store.lease_seconds = 5
    held = HeldTool(client, monkeypatch)
    store, real, calls = held.store, held.store.heartbeat, []

    def heartbeat(id, owner):
        calls.append(1)
        if len(calls) == 2: time.sleep(5.5)
        return real(id, owner)
    monkeypatch.setattr(store, 'heartbeat', heartbeat)
    run = asyncio.create_task(held.start())
    while len(calls) < 2: await asyncio.sleep(0.01)
    late, taken = time.monotonic(), None
    while taken is None and time.monotonic() < late + 5.3:
        taken = store.claim_next('B'); await asyncio.sleep(0.05)
    print(f'second heartbeat delayed 5.5 s before its statement, lease 5 s: B claims after {time.monotonic() - late:.1f} s: {taken is not None}, '
          f'graph task of A still runs: {not run.done()}, A can write: {store.worker_event(held.run_id, held.worker.owner, {"kind": "node", "node_id": "input", "status": "running"})}')
    await run
    print(f'A stops when its heartbeat returns, {time.monotonic() - late:.1f} s after the call; its tool call completed: {bool(held.completed)}')


if __name__ == '__main__':
    print(f'Part 1. Lease {LEASE} s')
    for wait in (3.4, 2.7):
        for end in ('rollback', 'commit'): locked('sqlite', 'reader', wait, end)
        for kind in ('update', 'select'):
            for end in ('rollback', 'commit'): locked('postgres', kind, wait, end)
    print('Part 2')
    with tempfile.TemporaryDirectory() as d, pytest.MonkeyPatch.context() as patch:
        patch.setenv('VECTOR_DATA_DIR', f'{d}/vectors')
        with TestClient(create_app(f'sqlite:///{d}/relay.db', Fernet.generate_key(), auth_enabled=False, embedded_worker=False)) as client:
            asyncio.run(slow_call(client, patch))
