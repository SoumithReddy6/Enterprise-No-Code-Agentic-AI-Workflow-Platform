"""W06, W07: the supervisor loop of a run and the serve loop of a worker (docs/specs/concurrency.md
sections 2.2 and 2.4; DEF-09).

The heartbeat runs at a third of the lease, and every exit path of the loop stops the graph
task. An idle worker polls less often, and a stop signal releases the runs in flight. PostgreSQL
cases run only with RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app import worker as worker_module
from backend.app.storage import Store
from backend.app.worker import Worker
from backend.tests.test_claim_rules import (approval_status, expire_approvals, journal_lines, save_text, stored,
                                             waits_for_approval)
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


# --------------------------------------------------------------------------- W07: idle polling and stop

class HeldModel:
    """An Ollama endpoint that accepts a request and does not answer it before `close`."""
    def __init__(self):
        self.calls, self.release = 0, threading.Event()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                owner.calls += 1
                owner.release.wait(60)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


MODEL_FLOW = {'version': 1, 'name': 'Held model', 'nodes': [
    {'id': 'input', 'type': 'chat_input'},
    {'id': 'model', 'type': 'llm', 'inputs': {'prompt': 'input.message'}, 'config': {'provider': 'ollama', 'model': 'held'}},
    {'id': 'out', 'type': 'response', 'inputs': {'text': 'model.text'}}],
    'edges': [{'id': 'a', 'source': 'input', 'target': 'model'}, {'id': 'b', 'source': 'model', 'target': 'out'}]}


def job_row(store, id):
    with store.engine.connect() as connection:
        return tuple(connection.execute(text('SELECT status, owner, lease_until FROM execution_jobs WHERE run_id=:id'), {'id': id}).one())


@pytest.mark.parametrize('kind', ['sqlite', 'postgres'])
@pytest.mark.parametrize('stop', [signal.SIGTERM, signal.SIGINT], ids=['SIGTERM', 'SIGINT'])
def test_sigterm_releases_runs_in_flight(kind, stop, tmp_path):
    """The real worker process. Without the release, the run waits for its 30 s lease to end."""
    key = Fernet.generate_key()
    with database(kind, tmp_path) as url:
        store, model = Store(url, key), HeldModel()
        process = None
        try:
            store.allow_model('ollama', 'held', '')
            id = store.create_run(MODEL_FLOW, 'hello')['id']
            env = {**os.environ, 'DATA_DIR': str(tmp_path), 'DATABASE_URL': url, 'CREDENTIAL_ENCRYPTION_KEY': key.decode(), 'OLLAMA_BASE_URL': model.url}
            env.pop('RELAY_LEASE_SECONDS', None)
            process = subprocess.Popen([sys.executable, '-m', 'backend.app.worker'], cwd=Path(__file__).resolve().parents[2], env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 30
            while not model.calls:
                assert process.poll() is None and time.monotonic() < deadline, 'the worker did not call the model'
                time.sleep(0.02)
            assert job_row(store, id)[0] == 'running'
            process.send_signal(stop)
            sent = time.monotonic()
            while job_row(store, id) != ('queued', '', 0):
                assert time.monotonic() < sent + 2, f'the run was not released: {job_row(store, id)}, exit {process.poll()}'
                time.sleep(0.02)
            assert process.wait(timeout=10) == 0
            assert store.run(id)['status'] == 'queued' and model.calls == 1
        finally:
            if process and process.poll() is None:
                process.kill()
                process.wait()
            model.close()
            store.engine.dispose()


@pytest.mark.asyncio
async def test_a_second_signal_does_not_interrupt_the_release():
    """A terminal and a process manager can both send a signal. The release must still finish."""
    serving, released, finish = asyncio.Event(), [], asyncio.Event()

    class SlowRelease:
        async def serve(self):
            serving.set()
            try: await asyncio.Event().wait()
            finally:
                await finish.wait()
                released.append(True)
    stopped = asyncio.create_task(worker_module.serve_until_stopped(SlowRelease()))
    await asyncio.wait_for(serving.wait(), 5)
    for _ in range(3):  # The handlers are installed before serve starts, so pytest itself is not stopped.
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(0.05)
        # Checked before the next signal: after the end the handlers are gone, and it would stop pytest.
        assert not stopped.done(), 'a repeated signal interrupted the release'
    finish.set()
    await asyncio.wait_for(stopped, 5)
    assert released == [True]


@pytest.mark.asyncio
async def test_a_stop_during_a_claim_releases_the_claimed_run(client, monkeypatch):
    """A claim commits in its own thread. A stop at that moment must not leave the run to its lease."""
    store = client.app.state.store
    id = client.post('/api/runs', json={'workflow': ECHO, 'message': 'hello'}).json()['id']
    in_claim, go_on, claimed, real = threading.Event(), threading.Event(), threading.Event(), store.claim_next

    def claim_next(owner):
        in_claim.set()
        assert go_on.wait(10)
        try: return real(owner)
        finally: claimed.set()
    monkeypatch.setattr(store, 'claim_next', claim_next)
    serving = asyncio.create_task(Worker(store).serve())
    assert await asyncio.to_thread(in_claim.wait, 10)
    serving.cancel()
    await asyncio.sleep(0.05)  # The stop reaches the worker while the claim is still in its thread.
    go_on.set()
    await asyncio.gather(serving, return_exceptions=True)
    assert await asyncio.to_thread(claimed.wait, 10)
    assert serving.cancelled()
    assert job_row(store, id) == ('queued', '', 0)


def lines(caplog, id):
    """What the journal says about the job of the run and about the worker, as (event, status, error type)."""
    rows = [json.loads(record.getMessage()) for record in caplog.records if record.name == 'relay.journal']
    return [(row['event'], row.get('status'), row.get('error_type')) for row in rows
            if row['event'].startswith('worker.') or row['run_id'] == id and row['event'].startswith(('job.', 'run.'))]


def lost_connection(*args):
    raise OperationalError('UPDATE', {}, Exception('the connection was lost'))


FAILED_RELEASE = ('run.release_failure', None, 'OperationalError')


@pytest.mark.asyncio
async def test_a_failed_release_during_a_claim_is_reported_once(client, monkeypatch, caplog):
    """W07 review R4: the stop dropped the error, so nothing said that the run waits for its lease."""
    store = client.app.state.store
    id = client.post('/api/runs', json={'workflow': ECHO, 'message': 'hello'}).json()['id']
    claimed, go_on, real = threading.Event(), threading.Event(), store.claim_next

    def claim_next(owner):
        taken = real(owner)
        claimed.set()
        assert go_on.wait(10)
        return taken
    monkeypatch.setattr(store, 'claim_next', claim_next)
    monkeypatch.setattr(store, 'release', lost_connection)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(Worker(store).serve())
        assert await asyncio.to_thread(claimed.wait, 10)
        serving.cancel()
        await asyncio.sleep(0.05)  # The stop reaches the worker while the claim is still in its thread.
        go_on.set()
        await asyncio.wait({serving}, timeout=5)
    assert serving.cancelled(), 'the stop must still finish'
    assert lines(caplog, id) == [('job.lease_acquired', None, None), FAILED_RELEASE]
    assert job_row(store, id)[0] == 'running', 'the run waits for its lease'


@pytest.mark.asyncio
async def test_a_stop_reports_a_claim_that_failed(client, monkeypatch, caplog):
    """The claim can commit and then fail: the run holds its lease, and there is no run to release."""
    store = client.app.state.store
    in_claim, go_on = threading.Event(), threading.Event()

    def claim_next(owner):
        in_claim.set()
        assert go_on.wait(10)
        lost_connection()
    monkeypatch.setattr(store, 'claim_next', claim_next)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(Worker(store).serve())
        assert await asyncio.to_thread(in_claim.wait, 10)
        serving.cancel()
        await asyncio.sleep(0.05)
        go_on.set()
        await asyncio.wait({serving}, timeout=5)
    assert serving.cancelled()
    assert lines(caplog, 'none') == [('worker.poll_failure', None, 'OperationalError')]


@pytest.mark.asyncio
@pytest.mark.parametrize('fails', ['release', 'cancel_requested'])
async def test_a_failed_release_of_a_run_in_flight_is_reported_once(client, monkeypatch, caplog, fails):
    """The database can fail at the release or at the read before it. The run waits for its lease in both cases."""
    held = HeldTool(client, monkeypatch)
    monkeypatch.setattr(held.store, fails, lost_connection)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(held.worker.serve())
        await asyncio.wait_for(held.in_flight.wait(), 10)
        caplog.clear()
        serving.cancel()
        await asyncio.wait({serving}, timeout=5)
    assert serving.cancelled(), 'the stop must still finish'
    assert not held.completed, 'the step in progress was stopped'
    assert lines(caplog, held.run_id) == [FAILED_RELEASE], 'one line, and none that says "released"'
    assert job_row(held.store, held.run_id)[0] == 'running'


@pytest.mark.asyncio
async def test_an_unsettled_write_stops_for_a_person_after_a_failed_release(client, monkeypatch):
    """The lease gives the run back. The write marker is still there, so the write is not sent again."""
    held = HeldTool(client, monkeypatch)
    with monkeypatch.context() as patch:
        patch.setattr(held.store, 'release', lost_connection)
        serving = asyncio.create_task(held.worker.serve())
        await asyncio.wait_for(held.in_flight.wait(), 10)
        serving.cancel()
        await asyncio.wait({serving}, timeout=5)
    held.in_flight.clear()
    assert held.store.claim_next('early') is None
    with held.store.engine.begin() as connection: connection.execute(text('UPDATE execution_jobs SET lease_until=0'))
    await held.start()
    run = held.store.run(held.run_id)
    assert run['status'] == 'failed' and 'may have performed an external write' in run['error']
    assert not held.in_flight.is_set(), 'the write was sent again'
    with pytest.raises(ValueError, match='may have performed an external write'): held.store.resume_run(held.run_id)


@pytest.mark.asyncio
async def test_a_stop_reports_the_error_of_an_execution(monkeypatch, caplog):
    """The loop reports the error of a finished execution. The stop collected the same error and dropped it."""
    worker = object.__new__(Worker)
    worker.store, worker.owner, worker.concurrency = ScriptedQueue({'id': 'run'}), 'idle', 1
    worker.store.worker_seen = lambda owner: None
    monkeypatch.setattr(worker_module.approvals, 'expire_pending', lambda store: None)
    started = asyncio.Event()

    async def execute(job):
        started.set()
        try: await asyncio.Event().wait()
        finally: raise RuntimeError('the run could not be finished')
    worker.execute = execute
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(worker.serve())
        await asyncio.wait_for(started.wait(), 5)
        serving.cancel()
        await asyncio.wait({serving}, timeout=5)
    assert serving.cancelled()
    assert lines(caplog, 'run') == [('worker.execution_failure', None, 'RuntimeError')]


LOST = ('job.lease_lost', None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize('ending', ['stop', 'cancel', 'success', 'failed'])
async def test_a_worker_that_lost_its_lease_says_so(client, monkeypatch, caplog, ending):
    """W07 re-check R11: the fence refused the write, and the journal still said "released" (or "cancelled")."""
    held = HeldTool(client, monkeypatch)
    store, finish_run = held.store, held.store.finish_run

    def lose_the_lease():
        with store.engine.begin() as connection: connection.execute(text('UPDATE execution_jobs SET lease_until=0'))

    def finish_too_late(*args, **data):
        lose_the_lease()
        return finish_run(*args, **data)
    if ending == 'success': monkeypatch.setattr(store, 'finish_run', finish_too_late)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(held.worker.serve())
        await asyncio.wait_for(held.in_flight.wait(), 10)
        if ending == 'cancel': store.request_cancel(held.run_id)
        if ending != 'success': lose_the_lease()  # 'failed': the worker cannot save the result of the step.
        monkeypatch.setattr(store, 'claim_next', lambda owner: None)  # No new claim: the journal shows only this worker.
        owner, marker = job_row(store, held.run_id)[1], store.run(held.run_id)['write_nodes']
        caplog.clear()
        if ending in ('success', 'failed'):
            held.release.set()
            async with asyncio.timeout(10):
                while not lines(caplog, held.run_id): await asyncio.sleep(0.02)
        serving.cancel()
        await asyncio.wait({serving}, timeout=5)
    rows = [row for row in lines(caplog, held.run_id) if row[0] != 'run.failure']
    assert rows == [LOST], 'one line, and it does not say that this worker ended the run'
    assert job_row(store, held.run_id) == ('running', owner, 0), 'the fence still refuses the write'
    assert store.run(held.run_id)['status'] == 'running'
    if ending != 'success': assert store.run(held.run_id)['write_nodes'] == marker != [], 'the marker stays'


@pytest.mark.asyncio
@pytest.mark.parametrize('ending, status', [('stop', 'released'), ('cancel', 'cancelled')])
async def test_a_worker_that_holds_its_lease_reports_the_end_of_the_run(client, monkeypatch, caplog, ending, status):
    """The control of the test above."""
    held = HeldTool(client, monkeypatch)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(held.worker.serve())
        await asyncio.wait_for(held.in_flight.wait(), 10)
        if ending == 'cancel': held.store.request_cancel(held.run_id)
        caplog.clear()
        serving.cancel()
        await asyncio.wait({serving}, timeout=5)
    assert lines(caplog, held.run_id) == [('run.finish', status, None)]
    assert job_row(held.store, held.run_id)[0] == {'released': 'queued'}.get(status, status)


@pytest.mark.asyncio
@pytest.mark.parametrize('lease', ['lost', 'held'])
async def test_a_failed_approval_pause_says_if_the_lease_was_lost(client, monkeypatch, caplog, lease):
    """R17: the worker dropped the answer of finish_run, so nothing said that the run waits for another worker."""
    held = HeldTool(client, monkeypatch)
    store, pause = held.store, worker_module.approvals.pause
    id = store.create_run(store.run(held.run_id)['workflow'], '{}', approval_required=True)['id']
    store.request_cancel(held.run_id)

    def fail(*args, **kwargs):
        if lease == 'held': raise RuntimeError('the approval could not be saved')
        with store.engine.begin() as connection: connection.execute(text('UPDATE execution_jobs SET lease_until=0'))
        return pause(*args, **kwargs)  # The fence refuses it.
    monkeypatch.setattr(worker_module.approvals, 'pause', fail)
    job = store.claim_next(held.worker.owner)
    assert job['id'] == id
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        async with asyncio.timeout(15): await held.worker.execute(job)
    assert [row['run_id'] for row in journal_lines(caplog, 'approval.pause_failure')] == [id]
    assert [row for row in lines(caplog, id) if row[0] in ('job.lease_lost', 'run.finish')] == ([LOST] if lease == 'lost' else [])
    assert job_row(store, id)[0] == store.run(id)['status'] == ('running' if lease == 'lost' else 'failed')
    assert not held.in_flight.is_set(), 'nothing was sent'


@pytest.mark.asyncio
async def test_a_stop_during_a_claim_that_lost_its_lease_says_so(client, monkeypatch, caplog):
    """The claim commits, and its lease ends before the worker can give the run back."""
    store = client.app.state.store
    id = client.post('/api/runs', json={'workflow': ECHO, 'message': 'hello'}).json()['id']
    claimed, go_on, real = threading.Event(), threading.Event(), store.claim_next

    def claim_next(owner):
        taken = real(owner)
        with store.engine.begin() as connection: connection.execute(text('UPDATE execution_jobs SET lease_until=0'))
        claimed.set()
        assert go_on.wait(10)
        return taken
    monkeypatch.setattr(store, 'claim_next', claim_next)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        serving = asyncio.create_task(Worker(store).serve())
        assert await asyncio.to_thread(claimed.wait, 10)
        serving.cancel()
        await asyncio.sleep(0.05)
        go_on.set()
        await asyncio.wait({serving}, timeout=5)
    assert serving.cancelled()
    assert lines(caplog, id) == [('job.lease_acquired', None, None), LOST]
    assert job_row(store, id)[0] == 'running'


# --------------------------------------------------------------------------- the approval sweep (R7, R8, C3)

async def served_until_success(store, id):
    """Run the real worker loop until the run succeeds. False when that takes too long."""
    serving = asyncio.create_task(Worker(store).serve())
    try:
        for _ in range(200):
            if store.run_status(id, 'two') == 'success': return True
            await asyncio.sleep(0.02)
        return False
    finally:
        serving.cancel()
        await asyncio.gather(serving, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('client, table, column, value', [  # PostgreSQL cannot store the last three.
    pytest.param('sqlite', 'runs', 'data', None, id='sqlite-metrics'),
    pytest.param('postgres', 'runs', 'data', None, id='postgres-metrics'),
    pytest.param('sqlite', 'runs', 'accounting', b'{"tokens_spent": "\xff"}', id='sqlite-accounting-not-utf8'),
    pytest.param('sqlite', 'run_approvals', 'payload', b'{"value": ', id='sqlite-payload-not-json'),
    pytest.param('sqlite', 'run_approvals', 'payload', b'{"value": "\xff"}', id='sqlite-payload-not-utf8'),
], indirect=['client'])
async def test_one_bad_approval_does_not_stop_the_worker(client, caplog, table, column, value):
    """The sweep runs before the claims, so one approval that it could not close stopped every tenant."""
    store = client.app.state.store
    (bad, first), (other, second) = (waits_for_approval(store) for _ in range(2))
    if value is None: value = json.dumps(json.loads(stored(store, bad)) | {'checkpoints': ['wrong']}).encode()
    save_text(store, first['id'] if table == 'run_approvals' else bad, value, column, table)
    expire_approvals(store)
    healthy = store.create_run(ECHO, 'hello', tenant_id='two')['id']
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        assert await served_until_success(store, healthy), 'the run of the other tenant still waits'
    assert store.run(healthy, 'two')['output'] == 'hello'
    assert [approval_status(store, approval) for approval in (first, second)] == ['expired'] * 2
    assert [job_row(store, id) for id in (bad, other)] == [('cancelled', '', 0)] * 2
    assert not journal_lines(caplog, 'approval.sweep_failure') and not journal_lines(caplog, 'worker.poll_failure')
    if table == 'run_approvals' or column == 'accounting':
        assert stored(store, first['id'] if table == 'run_approvals' else bad, column, table) == value, 'the saved value stays'


@pytest.mark.asyncio
async def test_an_error_in_the_approval_sweep_is_logged_and_the_claims_continue(client, monkeypatch, caplog):
    store = client.app.state.store
    healthy = store.create_run(ECHO, 'hello', tenant_id='two')['id']

    def expire_pending(store): raise RuntimeError('an approval that nobody foresaw')
    monkeypatch.setattr(worker_module.approvals, 'expire_pending', expire_pending)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        assert await served_until_success(store, healthy), 'an error in the sweep stopped the claims'
    line, = journal_lines(caplog, 'approval.sweep_failure')  # Once in five seconds, not at each poll.
    assert line['error_type'] == 'RuntimeError' and line['worker_id'] and 'foresaw' not in json.dumps(line)
    assert not journal_lines(caplog, 'worker.poll_failure')


ECHO = {'version': 1, 'name': 'Echo', 'nodes': [
    {'id': 'input', 'type': 'chat_input'}, {'id': 'out', 'type': 'response', 'inputs': {'text': 'input.message'}}],
    'edges': [{'id': 'a', 'source': 'input', 'target': 'out'}]}


class ScriptedQueue:
    """The store of an idle worker: claim_next gives the scripted answers, then None."""
    lease_seconds = 30

    def __init__(self, *answers):
        self.answers, self.claims = list(answers), 0

    def claim_next(self, owner):
        self.claims += 1
        return self.answers.pop(0) if self.answers else None


async def polled(store, monkeypatch, seconds):
    """Run the serve loop on a controlled clock for `seconds`; return its sleeps."""
    now, sleeps, real_sleep = [0.0], [], asyncio.sleep
    worker = object.__new__(Worker)
    worker.store, worker.owner, worker.concurrency = store, 'idle', 4

    async def sleep(delay):
        sleeps.append(delay)
        now[0] += delay
        if now[0] >= seconds: raise asyncio.CancelledError
        await real_sleep(0)

    async def execute(job): pass
    worker.execute = execute
    store.worker_seen = lambda owner: None
    monkeypatch.setattr(worker_module.approvals, 'expire_pending', lambda store: None)
    monkeypatch.setattr(worker_module.asyncio, 'sleep', sleep)
    with pytest.raises(asyncio.CancelledError):
        await worker.serve()
    return sleeps


@pytest.mark.asyncio
async def test_idle_worker_backs_off_to_two_seconds(monkeypatch):
    store = ScriptedQueue()
    sleeps = await polled(store, monkeypatch, 5)
    assert store.claims <= 8, f'{store.claims} claims in the first 5 s of an empty queue'
    assert sleeps[:7] == pytest.approx([0.1, 0.2, 0.4, 0.8, 1.6, 2, 2][:len(sleeps)]) and len(sleeps) >= 6


@pytest.mark.asyncio
async def test_a_claimed_run_resets_the_idle_backoff(monkeypatch):
    store = ScriptedQueue(None, None, None, {'id': 'run'})
    sleeps = await polled(store, monkeypatch, 5)
    assert sleeps[:5] == pytest.approx([0.1, 0.2, 0.4, 0.1, 0.2])


def test_worker_slots_setting(client, monkeypatch):
    store = client.app.state.store

    def slots(value):
        monkeypatch.setenv('RELAY_WORKER_SLOTS', value)
        return Worker(store).concurrency
    for refused in ('0', '65', '1.5', 'all'):
        with pytest.raises(ValueError, match='RELAY_WORKER_SLOTS must be an integer between 1 and 64'): slots(refused)
    assert slots('1') == 1 and slots('64') == 64
    assert Worker(store, concurrency=2).concurrency == 2, 'an argument is stronger than the setting'
    monkeypatch.delenv('RELAY_WORKER_SLOTS')
    assert Worker(store).concurrency == 4
