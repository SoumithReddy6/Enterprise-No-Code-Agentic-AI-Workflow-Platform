"""W06: lease time comes only from the database clock (docs/specs/concurrency.md section 2.1, 2.2).

A host clock that is wrong must not end a live lease or hold an expired one. The tests move
the Python clock of the whole process; the database clock does not move with it. The oracle
reads the database clock with its own SQL, not with the expression under test.

PostgreSQL cases run only with RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from backend.app.readiness import database_probe
from backend.app.storage import Store
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

real_time = time.time


@pytest.fixture(params=['sqlite', 'postgres'])
def store(request, tmp_path):
    with database(request.param, tmp_path) as url:
        opened = Store(url, Fernet.generate_key())
        try: yield opened
        finally: opened.engine.dispose()


def skew(monkeypatch, seconds):
    monkeypatch.setattr('backend.app.storage.time.time', lambda: real_time() + seconds)


CLOCK = {'sqlite': "SELECT unixepoch('now', 'subsec')", 'postgresql': 'SELECT extract(epoch FROM clock_timestamp())'}


def database_clock(store):
    with store.engine.connect() as connection:
        return float(connection.scalar(text(CLOCK[store.engine.dialect.name])))


def lease_until(store, id):
    with store.engine.connect() as connection:
        return connection.scalar(text('SELECT lease_until FROM execution_jobs WHERE run_id=:id'), {'id': id})


def wait_for(condition, failure):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, failure
        time.sleep(0.05)


def wait_for_expiry(store, id):
    wait_for(lambda: database_clock(store) > lease_until(store, id), 'the lease did not expire')


def test_a_live_lease_is_not_taken_when_the_python_clock_is_one_hour_ahead(store, monkeypatch):
    store.create_run(sample(), 'go')
    assert store.claim_next('A')
    skew(monkeypatch, 3600)
    assert store.claim_next('B') is None


def test_the_fence_holds_when_the_python_clock_is_one_hour_ahead(store, monkeypatch):
    run = store.create_run(sample(), 'go')
    assert store.claim_next('A')
    skew(monkeypatch, 3600)
    assert store.worker_event(run['id'], 'A', {'kind': 'node', 'node_id': 'input', 'status': 'running'}) is True


def test_an_expired_lease_is_taken_when_the_python_clock_is_one_hour_behind(store, monkeypatch):
    run = store.create_run(sample(), 'go')
    assert store.claim_next('A', lease_seconds=1)
    wait_for_expiry(store, run['id'])
    skew(monkeypatch, -3600)
    taken = store.claim_next('B')
    assert taken is not None and taken['id'] == run['id']


def test_heartbeat_returns_none_false_true(store):
    id = store.create_run(sample(), 'go')['id']
    assert store.heartbeat(id, 'A') is None, 'a queued job has no lease'
    assert store.claim_next('A')
    assert store.heartbeat('no-such-run', 'A') is None
    assert store.heartbeat(id, 'B') is None, 'another owner'
    statements, commits = [], []
    count_statement = lambda connection, cursor, statement, *rest: statements.append(statement)
    count_commit = lambda connection: commits.append(1)
    event.listen(store.engine, 'before_cursor_execute', count_statement)
    event.listen(store.engine, 'commit', count_commit)
    try: assert store.heartbeat(id, 'A') is False
    finally:
        event.remove(store.engine, 'before_cursor_execute', count_statement)
        event.remove(store.engine, 'commit', count_commit)
    assert len(statements) == 1 and len(commits) == 1, statements
    assert store.request_cancel(id) == 'running'
    assert store.heartbeat(id, 'A') is True


def test_heartbeat_extends_a_live_lease_and_never_an_expired_one(store):
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=1)
    before = lease_until(store, id)
    assert store.heartbeat(id, 'A', lease_seconds=2) is False
    renewed = lease_until(store, id)
    assert renewed > before
    wait_for_expiry(store, id)
    assert store.heartbeat(id, 'A') is None
    assert lease_until(store, id) == renewed


@pytest.mark.parametrize('store', ['postgres'], indirect=True)
@pytest.mark.parametrize('end', ['rollback', 'commit'])
def test_a_heartbeat_that_waits_for_the_row_longer_than_the_lease_is_lost(store, end):
    """W06 review R1. PostgreSQL computes the new deadline before it waits for a locked row.

    After a rollback it writes that old deadline, already past, so "held" would let two workers
    run. This blocker updates the row, so after its commit PostgreSQL evaluates the statement
    again and finds the lease expired.
    """
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=3)
    # The blocker closes before the pool, so a failed assertion cannot leave the heartbeat waiting.
    with ThreadPoolExecutor(1) as pool, Session(store.engine) as blocker:
        assert store._fence(blocker, id, 'A')  # The row lock that every worker write takes.
        pid = blocker.scalar(text('SELECT pg_backend_pid()'))

        def heartbeat_waits():
            with store.engine.connect() as connection:
                return connection.scalar(text('SELECT count(*) FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid))'), {'pid': pid})
        renewal = pool.submit(store.heartbeat, id, 'A', 3)
        wait_for(heartbeat_waits, 'the heartbeat did not wait for the row')
        waiting_since = database_clock(store)
        assert waiting_since < lease_until(store, id), 'the lease must be live when the wait starts'
        wait_for(lambda: database_clock(store) > waiting_since + 3, 'the database clock stopped')
        assert not renewal.done()
        getattr(blocker, end)()
        answer = renewal.result(timeout=10)
    assert answer is None, 'the worker was told that it holds a lease that is over'
    taken = store.claim_next('B')
    assert taken is not None and taken['id'] == id


@pytest.mark.parametrize('store', ['sqlite'], indirect=True)
@pytest.mark.parametrize('end', ['rollback', 'commit'])
def test_a_heartbeat_whose_commit_waits_longer_than_the_lease_is_lost(store, end):
    """W06 re-check R1. A SQLite reader does not stop the UPDATE; it stops the COMMIT after it.

    The new deadline is then already past when the heartbeat returns, however the reader ends.
    """
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=3)
    committing = threading.Event()
    # The reader closes before the pool, so a failed assertion cannot leave the heartbeat waiting.
    with ThreadPoolExecutor(1) as pool, Session(store.engine) as reader:
        reader.execute(text('BEGIN'))
        deadline = reader.scalar(text('SELECT lease_until FROM execution_jobs WHERE run_id=:id'), {'id': id})
        event.listen(store.engine, 'commit', lambda connection: committing.set())
        renewal = pool.submit(store.heartbeat, id, 'A', 3)
        assert committing.wait(10), 'the heartbeat did not reach its commit'
        # A commit that waits also stops every new reader, so this reader gives the database clock.
        clock = lambda: reader.scalar(text(CLOCK['sqlite']))
        waiting_since = clock()
        assert waiting_since < deadline, 'the lease must be live when the wait starts'
        wait_for(lambda: clock() > waiting_since + 3, 'the database clock stopped')
        assert not renewal.done()
        getattr(reader, end)()
        answer = renewal.result(timeout=10)
    assert answer is None, 'the worker was told that it holds a lease that is over'
    taken = store.claim_next('B')
    assert taken is not None and taken['id'] == id


def freeze_monotonic_clock(monkeypatch):
    """The worker's monotonic clock stops, as it can while a computer sleeps. Only storage.py sees it."""
    monkeypatch.setattr('backend.app.storage.time', SimpleNamespace(monotonic=lambda: 100.0, time=time.time, perf_counter=time.perf_counter))


@pytest.mark.parametrize('store', ['postgres'], indirect=True)
@pytest.mark.parametrize('blocker_sql, end', [
    pytest.param('UPDATE execution_jobs SET owner=owner WHERE run_id=:id', 'rollback', id='update-rollback'),
    pytest.param('SELECT run_id FROM execution_jobs WHERE run_id=:id FOR UPDATE', 'commit', id='select-commit')])
def test_a_row_wait_is_lost_when_the_monotonic_clock_stops(store, monkeypatch, blocker_sql, end):
    """W07, open from W06: the measured duration of the call is 0 here, so only the database can tell.

    PostgreSQL computes the new deadline before it waits, and neither blocker makes it compute the
    deadline again. RETURNING reads the database clock after the wait.
    """
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=3)
    freeze_monotonic_clock(monkeypatch)
    # The blocker closes before the pool, so a failed assertion cannot leave the heartbeat waiting.
    with ThreadPoolExecutor(1) as pool, Session(store.engine) as blocker:
        blocker.execute(text(blocker_sql), {'id': id})
        pid = blocker.scalar(text('SELECT pg_backend_pid()'))

        def heartbeat_waits():
            with store.engine.connect() as connection:
                return connection.scalar(text('SELECT count(*) FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid))'), {'pid': pid})
        renewal = pool.submit(store.heartbeat, id, 'A', 3)
        wait_for(heartbeat_waits, 'the heartbeat did not wait for the row')
        waiting_since = database_clock(store)
        assert waiting_since < lease_until(store, id), 'the lease must be live when the wait starts'
        wait_for(lambda: database_clock(store) > waiting_since + 3, 'the database clock stopped')
        assert not renewal.done()
        getattr(blocker, end)()
        answer = renewal.result(timeout=10)
    assert answer is None, 'the worker was told that it holds a lease that is over'
    taken = store.claim_next('B')
    assert taken is not None and taken['id'] == id


def test_a_commit_that_is_slower_than_the_lease_is_lost(store):
    """The other check: RETURNING is read before the commit, so only the measured duration sees this."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=5)
    slow_commit = lambda connection: time.sleep(1.1)
    event.listen(store.engine, 'commit', slow_commit)
    try: assert store.heartbeat(id, 'A', lease_seconds=1) is None
    finally: event.remove(store.engine, 'commit', slow_commit)
    taken = store.claim_next('B')
    assert taken is not None and taken['id'] == id


def test_lease_seconds_setting_bounds(tmp_path, monkeypatch):
    def lease(value):
        monkeypatch.setenv('RELAY_LEASE_SECONDS', value)
        opened = Store(f'sqlite:///{tmp_path}/bounds.db', Fernet.generate_key())
        opened.engine.dispose()
        return opened.lease_seconds
    for refused in ('4', '601', '5.5', 'soon'):
        with pytest.raises(ValueError, match='RELAY_LEASE_SECONDS must be an integer between 5 and 600'): lease(refused)
    assert lease('5') == 5 and lease('600') == 600
    monkeypatch.delenv('RELAY_LEASE_SECONDS')
    default = Store(f'sqlite:///{tmp_path}/bounds.db', Fernet.generate_key())
    default.engine.dispose()
    assert default.lease_seconds == 30


def test_the_setting_is_the_lease_length_of_the_claim_and_the_heartbeat(store):
    store.lease_seconds = 100
    id = store.create_run(sample(), 'go')['id']
    for renew in (store.claim_next, lambda owner: store.heartbeat(id, owner)):
        before = database_clock(store)
        renew('A')
        # One second of slack: SQLite's clock has a resolution of one millisecond.
        assert before + 99 < lease_until(store, id) < database_clock(store) + 101


@pytest.mark.parametrize('hours', [1, -1])
def test_readiness_sees_only_a_live_lease_whatever_the_python_clock_says(store, monkeypatch, hours):
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A', lease_seconds=1)
    skew(monkeypatch, 3600 * hours)
    assert database_probe(store) is not None
    wait_for_expiry(store, id)
    assert database_probe(store) is None, 'no worker heartbeat and no live lease'
