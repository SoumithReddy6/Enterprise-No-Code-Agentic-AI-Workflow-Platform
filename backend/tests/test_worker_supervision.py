"""W06: the supervisor loop of a run (docs/specs/concurrency.md section 2.2; DEF-09).

The heartbeat runs at a third of the lease, and every exit path of the loop stops the graph
task. PostgreSQL cases run only with RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import asyncio
import time
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app import worker as worker_module
from backend.app.worker import Worker
from backend.tests.test_parallel_accounting import database
from backend.tests.test_platform_integration import write_flow


@pytest.fixture(params=['sqlite', 'postgres'])
def client(request, tmp_path, monkeypatch):
    from backend.app.main import create_app
    monkeypatch.setenv('VECTOR_DATA_DIR', str(tmp_path / 'vectors'))
    with database(request.param, tmp_path) as url:
        app = create_app(url, Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
        with TestClient(app) as c:
            yield c
        app.state.store.engine.dispose()


class HeldTool:
    """One tool call that stays in flight until `release`; a cancelled call never completes."""
    def __init__(self, client, monkeypatch):
        connection = client.post('/api/connections', json={'name': 'API', 'provider': 'http', 'endpoint': 'https://example.com'}).json()
        self.store = client.app.state.store
        self.worker = Worker(self.store)
        self.in_flight, self.release, self.completed = asyncio.Event(), asyncio.Event(), []
        monkeypatch.setattr(self.worker.tools, 'execute', self.execute)
        self.run_id = client.post('/api/runs', json={'workflow': write_flow(connection['id']).model_dump(), 'message': '{}'}).json()['id']

    async def execute(self, *args):
        self.in_flight.set()
        await self.release.wait()  # A cancelled task stops here and never records completion.
        self.completed.append('sent')
        return 'accepted'

    async def start(self):
        # The worker absorbs a cancel, so an expired hang guard would look like a normal end.
        async with asyncio.timeout(15) as guard:
            await self.worker.execute(self.store.claim_next(self.worker.owner))
        assert not guard.expired(), 'the worker did not stop by itself'

    def fail_heartbeat_in_flight(self, monkeypatch):
        real = self.store.heartbeat

        def heartbeat(id, owner, lease_seconds=None):
            if self.in_flight.is_set():
                raise RuntimeError('database connection lost')
            return real(id, owner) if lease_seconds is None else real(id, owner, lease_seconds)
        monkeypatch.setattr(self.store, 'heartbeat', heartbeat)


@pytest.mark.asyncio
async def test_a_heartbeat_error_cancels_the_graph_task(client, monkeypatch):
    """DEF-09, moved from backend/tests/defects/. The lease is short only to make the test fast."""
    client.app.state.store.lease_seconds = 5
    held = HeldTool(client, monkeypatch)
    held.fail_heartbeat_in_flight(monkeypatch)
    await held.start()
    assert held.store.run(held.run_id)['status'] == 'failed'  # Control: the worker gave the run up.
    held.release.set()
    await asyncio.sleep(0.2)
    assert held.completed == [], 'DEF-09: the graph task kept running after the worker finished the run as failed'


@pytest.mark.asyncio
async def test_a_heartbeat_error_cancels_the_graph_task_when_the_run_cannot_be_finished(client, monkeypatch):
    """The database is down: finish_run raises too, and the job keeps its lease."""
    client.app.state.store.lease_seconds = 5
    held = HeldTool(client, monkeypatch)
    held.fail_heartbeat_in_flight(monkeypatch)

    def finish_run(*args, **updates):
        raise RuntimeError('database connection lost')
    monkeypatch.setattr(held.store, 'finish_run', finish_run)
    with pytest.raises(RuntimeError, match='database connection lost'):
        await held.start()
    held.release.set()
    await asyncio.sleep(0.2)
    assert held.completed == [], 'DEF-09: the graph task kept running after the worker gave the run up'


@pytest.mark.asyncio
@pytest.mark.parametrize('lease, shortest, longest', [pytest.param(30, 9, 11, id='30s'), pytest.param(6, 1.8, 2.2, id='6s')])
async def test_heartbeat_interval_is_a_third_of_the_lease(client, monkeypatch, lease, shortest, longest):
    client.app.state.store.lease_seconds = lease
    held = HeldTool(client, monkeypatch)
    # The interval runs from the start of one heartbeat to the start of the next. The worker starts
    # a heartbeat as soon as the wait before it ends, so the first heartbeat has no interval here.
    timeouts, starts, intervals, real_wait = [], [], [], asyncio.wait

    async def fake_wait(tasks, *, timeout=None, **options):
        timeouts.append(timeout)
        intervals.extend(time.monotonic() + timeout - start for start in starts[-1:])
        if len(intervals) == 20:
            held.release.set()
        try: return await real_wait(tasks, timeout=0.01, **options)
        finally: starts.append(time.monotonic())
    monkeypatch.setattr(worker_module.asyncio, 'wait', fake_wait)
    await held.start()
    assert held.store.run(held.run_id)['status'] == 'success' and held.completed == ['sent']
    assert len(intervals) >= 20 and all(shortest <= interval for interval in intervals), intervals
    assert all(timeout <= longest for timeout in timeouts), timeouts
    assert max(intervals) - min(intervals) > (longest - shortest) / 10, 'no jitter: workers started together would write together'


@pytest.mark.asyncio
async def test_the_wait_after_a_heartbeat_is_only_the_rest_of_the_interval(client, monkeypatch):
    """W06 second re-check R9. The test controls the worker's clock and the jitter, so a slow machine
    cannot change the result. The heartbeat takes 0.4 s of an interval of 6 / 3 * 1.1 = 2.2 s.
    """
    client.app.state.store.lease_seconds = 6
    held = HeldTool(client, monkeypatch)
    now, timeouts, real_heartbeat, real_wait = [100.0], [], held.store.heartbeat, asyncio.wait

    def heartbeat(id, owner):
        answer = real_heartbeat(id, owner)
        now[0] += 0.4
        return answer

    async def fake_wait(tasks, *, timeout=None, **options):
        timeouts.append(timeout)
        held.release.set()
        return await real_wait(tasks, timeout=0.01, **options)
    monkeypatch.setattr(held.store, 'heartbeat', heartbeat)
    monkeypatch.setattr(worker_module, 'time', SimpleNamespace(monotonic=lambda: now[0], perf_counter=time.perf_counter))
    monkeypatch.setattr(worker_module, 'random', SimpleNamespace(uniform=lambda low, high: high))
    monkeypatch.setattr(worker_module.asyncio, 'wait', fake_wait)
    await held.start()
    assert held.store.run(held.run_id)['status'] == 'success' and held.completed == ['sent']
    assert timeouts[0] == pytest.approx(1.8), 'the next heartbeat is due 2.2 s after the start of the last one'


@pytest.mark.asyncio
async def test_no_other_worker_can_claim_after_a_heartbeat_that_used_most_of_the_lease(client, monkeypatch):
    """W06 re-check R8. The new deadline counts from before the wait, so a wait that is shorter
    than the lease leaves little time. The next heartbeat must not wait for a whole interval.

    The blocker rolls back. It holds the job row on PostgreSQL, and a read transaction, which
    stops the commit, on SQLite.
    """
    store = client.app.state.store
    store.lease_seconds = 6
    held = HeldTool(client, monkeypatch)
    started, answers, real = [], [], store.heartbeat

    def heartbeat(id, owner):
        started.append(time.monotonic())
        answers.append(real(id, owner))
        return answers[-1]
    monkeypatch.setattr(store, 'heartbeat', heartbeat)

    async def until(condition):
        async with asyncio.timeout(10):
            while not condition(): await asyncio.sleep(0.01)
    run = asyncio.create_task(held.start())
    await asyncio.wait_for(held.in_flight.wait(), 10)
    with Session(store.engine) as blocker:
        if store.engine.dialect.name == 'postgresql':
            assert store._fence(blocker, held.run_id, held.worker.owner)
        else:
            blocker.execute(text('BEGIN'))
            blocker.execute(text('SELECT lease_until FROM execution_jobs')).all()
        before = len(answers)
        await until(lambda: len(started) > before)
        # 0.9 s of the lease is left: less than the shortest interval, 1.8 s.
        await until(lambda: time.monotonic() > started[before] + 5.1)
        assert len(answers) == before, 'the heartbeat did not wait'
        blocker.rollback()
    await until(lambda: len(answers) > before)
    assert answers[before] is False, 'control: the lease was still live when the heartbeat returned'
    taken = None
    while taken is None and time.monotonic() < started[before] + 6.5:
        taken = await asyncio.to_thread(store.claim_next, 'B')
        await asyncio.sleep(0.05)
    still_running = not run.done()
    held.release.set()
    await run
    assert still_running and taken is None, 'another worker claimed the run while the first one still ran'
    assert held.completed == ['sent'] and store.run(held.run_id)['status'] == 'success'


@pytest.mark.asyncio
async def test_the_cancel_route_waits_for_the_next_heartbeat(client, monkeypatch):
    """The worker learns of a cancel at its next heartbeat, so the route waits longer than one interval."""
    import httpx
    client.app.state.store.lease_seconds = 5
    held = HeldTool(client, monkeypatch)
    run = asyncio.create_task(held.start())
    await asyncio.wait_for(held.in_flight.wait(), 10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(client.app), base_url='http://testserver', timeout=30) as http:
        answer = (await http.post(f'/api/runs/{held.run_id}/cancel')).json()
    await run
    assert answer == {'status': 'cancelled'} and held.completed == []


@pytest.mark.asyncio
async def test_a_lost_lease_stops_the_graph_task_and_leaves_the_run_to_its_new_owner(client, monkeypatch):
    client.app.state.store.lease_seconds = 5
    held = HeldTool(client, monkeypatch)
    run = asyncio.create_task(held.start())
    await asyncio.wait_for(held.in_flight.wait(), 10)
    with held.store.engine.begin() as connection:
        connection.execute(text("UPDATE execution_jobs SET owner='other-worker' WHERE run_id=:id"), {'id': held.run_id})
    await run  # The old worker stops at its next heartbeat; the tool call is still held.
    held.release.set()
    await asyncio.sleep(0.2)
    assert held.completed == [] and held.store.run(held.run_id)['status'] == 'running'
