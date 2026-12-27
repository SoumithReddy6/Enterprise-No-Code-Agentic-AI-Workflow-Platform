"""W07: what the claim decides before a worker runs anything (docs/specs/concurrency.md section 2.3).

The claim counts attempts, stops a run that kills its worker every time (DEF-04), finishes a run
whose cancel no worker read (DEF-05) and skips a job that has no run (DEF-07). Those three tests
moved here from backend/tests/defects/.

Every test runs on SQLite and on PostgreSQL with both claim strategies. PostgreSQL cases run only
with RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app import approvals
from backend.app.accounting_state import zero_snapshot
from backend.app.storage import JobRecord, RunRecord, Store
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

LIMIT = 5  # The default of RELAY_MAX_CLAIM_ATTEMPTS.
STOPPED = 'This run was started 5 times and never finished. It was stopped (max_attempts).'


@pytest.fixture(params=['sqlite', 'postgres-cas', 'postgres-skip_locked'])
def store(request, tmp_path, monkeypatch):
    kind, _, strategy = request.param.partition('-')
    monkeypatch.delenv('RELAY_MAX_CLAIM_ATTEMPTS', raising=False)
    if strategy: monkeypatch.setenv('RELAY_CLAIM_STRATEGY', strategy)
    else: monkeypatch.delenv('RELAY_CLAIM_STRATEGY', raising=False)
    with database(kind, tmp_path) as url:
        opened = Store(url, Fernet.generate_key())
        try: yield opened
        finally: opened.engine.dispose()


def job(store, id):
    with store.engine.connect() as connection:
        return dict(connection.execute(text('SELECT * FROM execution_jobs WHERE run_id=:id'), {'id': id}).mappings().one())


def worker_dies(store, id):
    """No finish and no release: the lease ends by itself."""
    with store.engine.begin() as connection:
        connection.execute(text('UPDATE execution_jobs SET lease_until=0 WHERE run_id=:id'), {'id': id})


def killed(store, id, times):
    """`times` workers claim the run, and each one dies."""
    for attempt in range(times):
        taken = store.claim_next(f'worker-{attempt}')
        assert taken is not None and taken['id'] == id
        worker_dies(store, id)


def run_events(store, id):
    return [event for event in store.run(id)['events'] if event.get('kind') == 'run']


def statuses(store, id):
    return [event['status'] for event in run_events(store, id)]


def assert_job_is_closed(store, id, status):
    row = job(store, id)
    assert (row['status'], row['owner'], row['lease_until']) == (status, '', 0), row


def orphan(store, id, created=0.0):
    with Session(store.engine) as s:
        s.add(JobRecord(run_id=id, status='queued', created=created))
        s.commit()


# --------------------------------------------------------------------------- attempts (DEF-04)

def test_attempts_increase_once_for_each_claim(store):
    id = store.create_run(sample(), 'go')['id']
    assert job(store, id)['attempts'] == 0
    for attempt in (1, 2, 3):
        assert store.claim_next('A')['id'] == id
        assert store.heartbeat(id, 'A') is False and store.claim_next('B') is None
        assert job(store, id)['attempts'] == attempt, 'a heartbeat and a refused claim are not attempts'
        worker_dies(store, id)


def test_a_run_over_the_attempt_limit_is_failed_in_the_claim_and_not_returned(store):
    """DEF-04: a run whose worker dies on every attempt was claimed again without end."""
    id = store.create_run(sample(), 'go')['id']
    claims = 0
    for attempt in range(25):
        if store.claim_next(f'worker-{attempt}') is None:
            break
        claims += 1
        worker_dies(store, id)
    assert claims == LIMIT, f'DEF-04: the run was claimed {claims} times'
    run = store.run(id)
    assert run['status'] == 'failed' and run['error'] == STOPPED and run['finished_at']
    assert statuses(store, id) == ['running'] * LIMIT + ['failed']
    assert run_events(store, id)[-1]['reason'] == 'max_attempts'
    assert_job_is_closed(store, id, 'failed')
    with Session(store.engine) as s:  # The operator values of a finished run are set.
        assert s.get(RunRecord, id).duration_seconds is not None
    assert store.claim_next('later') is None


def test_the_attempt_limit_setting(store, monkeypatch):
    def limit(value):
        monkeypatch.setenv('RELAY_MAX_CLAIM_ATTEMPTS', value)
        opened = Store(store.engine.url.render_as_string(hide_password=False), Fernet.generate_key())
        opened.engine.dispose()
        return opened.max_claim_attempts
    for refused in ('0', '101', '2.5', 'many'):
        with pytest.raises(ValueError, match='RELAY_MAX_CLAIM_ATTEMPTS must be an integer between 1 and 100'): limit(refused)
    assert limit('1') == 1 and limit('100') == 100
    assert store.max_claim_attempts == LIMIT
    store.max_claim_attempts = 2
    id = store.create_run(sample(), 'go')['id']
    killed(store, id, 2)
    assert store.claim_next('third') is None
    assert store.run(id)['error'].startswith('This run was started 2 times ')


def test_a_poison_run_with_an_unsettled_write_stays_unresumable(store):
    """I7: the stop keeps the write marker, so a resume still cannot send the write again."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('first')
    store.mark_write(id, 'first', 'send')
    worker_dies(store, id)
    killed(store, id, LIMIT - 1)
    assert store.claim_next('sixth') is None
    run = store.run(id)
    assert run['status'] == 'failed' and run['write_nodes'] == ['send']
    assert run['error'].startswith(STOPPED) and 'may have performed an external write' in run['error']
    assert run_events(store, id)[-1]['reason'] == 'max_attempts'
    with pytest.raises(ValueError, match='may have performed an external write'):
        store.resume_run(id)
    assert store.run(id)['status'] == 'failed' and store.claim_next('later') is None


def test_a_poison_run_with_a_settled_write_can_be_resumed(store):
    """The other side of the I7 case: a write with a stored result does not block the resume."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('first')
    store.mark_write(id, 'first', 'send')
    store.settle_write(id, 'first', 'send', 'sent')
    worker_dies(store, id)
    killed(store, id, LIMIT - 1)
    assert store.claim_next('sixth') is None
    assert store.run(id)['error'] == STOPPED
    store.resume_run(id)
    assert store.claim_next('after the resume')['id'] == id


def pause(store, id, owner):
    prepared = {'payload': {'url': 'https://example.com', 'body': '{}'}, 'connection_id': 'c'}
    approvals.pause(store, id, owner, approvals.ApprovalPause('send', 'send', 'send', prepared), accounting=zero_snapshot())
    return store.run(id)['approvals'][0]


def approve(store, id, approval):
    approvals.decide(store, id, 'local', approval['id'], approval['digest'], 'approve')


def test_resume_and_approval_reset_attempts(store):
    """A person asked for a new start, so the count starts again."""
    id = store.create_run(sample(), 'go')['id']
    killed(store, id, LIMIT)
    assert store.claim_next('sixth') is None and store.run(id)['status'] == 'failed'
    store.resume_run(id)
    assert job(store, id)['attempts'] == 0
    killed(store, id, LIMIT - 1)
    assert store.claim_next('A')
    approval = pause(store, id, 'A')
    assert job(store, id)['attempts'] == LIMIT, 'a pause is not a new start'
    approve(store, id, approval)
    assert job(store, id)['attempts'] == 0
    assert store.claim_next('B')['id'] == id


# --------------------------------------------------------------------------- cancel (DEF-05)

def test_a_cancelled_running_job_is_finished_as_cancelled_by_the_claim(store):
    """DEF-05: a cancel that the dead worker never read was ignored, and the run started again."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('dead-worker')
    assert store.request_cancel(id) == 'running'  # The flag is set; the worker never reads it.
    worker_dies(store, id)
    assert store.claim_next('new-worker') is None, 'DEF-05: a cancelled run was claimed and set running again'
    run = store.run(id)
    assert run['status'] == 'cancelled' and run['finished_at']
    assert statuses(store, id) == ['running', 'cancelled']
    assert_job_is_closed(store, id, 'cancelled')
    with Session(store.engine) as s:
        assert s.get(RunRecord, id).duration_seconds is not None


def test_a_cancel_closes_the_approval_that_no_worker_used(store):
    """The claim makes the same writes as a cancel of a queued run: the approval ends with the run."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A')
    approve(store, id, pause(store, id, 'A'))
    assert store.claim_next('dead-worker')
    assert store.request_cancel(id) == 'running'
    worker_dies(store, id)
    assert store.claim_next('new-worker') is None
    run = store.run(id)
    assert run['status'] == 'cancelled' and run['approvals'][0]['status'] == 'cancelled'
    with pytest.raises(ValueError, match='cannot be resumed'):
        store.resume_run(id)


def test_a_cancel_is_stronger_than_the_attempt_limit(store):
    id = store.create_run(sample(), 'go')['id']
    killed(store, id, LIMIT - 1)
    assert store.claim_next('fifth')
    assert store.request_cancel(id) == 'running'
    worker_dies(store, id)
    assert store.claim_next('sixth') is None
    assert store.run(id)['status'] == 'cancelled' and not store.run(id)['error']


# --------------------------------------------------------------------------- dead jobs (DEF-07)

def test_an_orphan_job_is_failed_and_the_next_run_is_claimed(store, caplog):
    """DEF-07: a job with no run raised in every claim and was always the first candidate."""
    orphan(store, 'orphan')
    id = store.create_run(sample(), 'go')['id']
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        try: taken = store.claim_next('worker')
        except Exception as exc: pytest.fail(f'DEF-07: claim_next raised {type(exc).__name__} and the valid run stays queued')
    assert taken and taken['id'] == id
    assert_job_is_closed(store, 'orphan', 'failed')
    journal = [json.loads(record.getMessage()) for record in caplog.records]
    assert [row['run_id'] for row in journal if row['event'] == 'job.orphan'] == ['orphan']


def test_more_dead_jobs_than_one_pick_do_not_hide_a_run(store):
    """Compare-and-set reads 20 candidates. When it closes all of them it must read again."""
    for number in range(45):
        orphan(store, f'orphan-{number}', created=float(number))
    id = store.create_run(sample(), 'go')['id']
    taken = store.claim_next('worker')
    assert taken and taken['id'] == id


@pytest.mark.parametrize('broken', ['loop_progress', 'checkpoints'])
def test_a_run_document_that_cannot_be_read_is_failed_and_the_next_run_is_claimed(store, caplog, broken):
    first = store.create_run(sample(), 'broken')['id']
    second = store.create_run(sample(), 'go')['id']
    with Session(store.engine) as s:
        row = s.get(RunRecord, first)
        row.data = {**row.data, broken: ['not', 'a', 'mapping']}
        s.commit()
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        taken = store.claim_next('worker')
    assert taken and taken['id'] == second
    with Session(store.engine) as s:
        row = s.get(RunRecord, first)
        assert row.status == row.data['status'] == 'failed' and 'could not be read' in row.data['error']
    assert job(store, first)['status'] == 'failed'
    journal = [json.loads(record.getMessage()) for record in caplog.records]
    assert [row['run_id'] for row in journal if row['event'] == 'job.unreadable'] == [first]


def break_document(store, id, **data):
    with Session(store.engine) as s:
        row = s.get(RunRecord, id)
        row.data = {**row.data, 'loop_progress': ['not', 'a', 'mapping'], **data}
        s.commit()


@pytest.mark.parametrize('starts,reason', [(0, 'could not be read'), (LIMIT, 'max_attempts')])
def test_an_unreadable_run_with_a_write_marker_warns_about_the_write(store, starts, reason):
    """Nothing can show that the write is settled, so "start a new run" alone could repeat it (I7)."""
    id = store.create_run(sample(), 'go')['id']
    break_document(store, id, write_nodes=['agent'])
    with store.engine.begin() as connection:
        connection.execute(text('UPDATE execution_jobs SET attempts=:starts'), {'starts': starts})
    assert store.claim_next('worker') is None
    with Session(store.engine) as s:
        data = s.get(RunRecord, id).data
    assert data['status'] == 'failed' and reason in data['error']
    assert 'may have performed an external write' in data['error'] and data['write_nodes'] == ['agent']
    assert job(store, id)['status'] == 'failed'


def test_a_database_error_after_the_claim_does_not_fail_the_run(store, monkeypatch):
    """The run is not broken: the claim raises, and the run is claimed again when the lease ends."""
    id = store.create_run(sample(), 'go')['id']

    def refuse(s, row): raise OperationalError('SELECT', {}, Exception('the connection was lost'))
    with monkeypatch.context() as patch:
        patch.setattr(Store, '_document', staticmethod(refuse))
        with pytest.raises(OperationalError): store.claim_next('A')
    assert job(store, id)['status'] == 'running' and statuses(store, id) == ['running']
    worker_dies(store, id)
    assert store.claim_next('B')['id'] == id


# --------------------------------------------------------------------------- strategies

def test_claim_strategy_setting(store, monkeypatch):
    sqlite = store.engine.dialect.name == 'sqlite'

    def strategy(value):
        monkeypatch.setenv('RELAY_CLAIM_STRATEGY', value)
        opened = Store(store.engine.url.render_as_string(hide_password=False), Fernet.generate_key())
        opened.engine.dispose()
        return opened.claim_strategy
    assert strategy('cas') == 'cas'
    assert strategy('skip_locked') == ('cas' if sqlite else 'skip_locked')
    assert strategy('') == ('cas' if sqlite else 'skip_locked'), 'the default'
    for refused in ('fifo', 'CAS'):
        with pytest.raises(ValueError, match='RELAY_CLAIM_STRATEGY must be cas or skip_locked'): strategy(refused)


@pytest.mark.parametrize('store', ['postgres-skip_locked'], indirect=True)
def test_skip_locked_does_not_wait_on_a_locked_candidate(store):
    first, second = (store.create_run(sample(), 'go')['id'] for _ in range(2))
    # The blocker closes before the pool, so a failed assertion cannot leave the claim waiting.
    with ThreadPoolExecutor(1) as pool, Session(store.engine) as blocker:
        blocker.execute(text('SELECT run_id FROM execution_jobs WHERE run_id=:id FOR UPDATE'), {'id': first})
        started = time.monotonic()
        claim = pool.submit(store.claim_next, 'B')
        try: taken = claim.result(timeout=1)
        except TimeoutError: pytest.fail('the claim waited for a row that another session holds')
        assert taken['id'] == second and time.monotonic() - started < 1
    assert store.claim_next('C')['id'] == first, 'the locked run was skipped, not lost'


def test_concurrent_claims_give_each_run_to_one_worker(store):
    """Control for both strategies: 8 claimers, 40 runs, no run claimed twice and none left."""
    ids = {store.create_run(sample(), 'go')['id'] for _ in range(40)}
    taken, lock = [], threading.Lock()

    def worker(number):
        misses = 0
        while misses < 20:  # A claim can lose every race and return None while runs are queued.
            claimed = store.claim_next(f'worker-{number}')
            if claimed is None:
                misses += 1
                time.sleep(0.01)
                continue
            with lock: taken.append(claimed['id'])
    with ThreadPoolExecutor(8) as pool: list(pool.map(worker, range(8)))
    assert len(taken) == 40 and set(taken) == ids
    assert all(statuses(store, id) == ['running'] for id in ids)


# --------------------------------------------------------------------------- columns for W15

def test_a_job_carries_the_tenant_of_its_run(store):
    id = store.create_run(sample(), 'go', tenant_id='one')['id']
    assert job(store, id)['tenant_id'] == 'one'
    # A run from before the job queue gets its job at startup, with its own tenant.
    with store.engine.begin() as connection:
        connection.execute(text('DELETE FROM execution_jobs'))
    Store(store.engine.url.render_as_string(hide_password=False), Fernet.generate_key()).engine.dispose()
    assert job(store, id)['tenant_id'] == 'one'


def test_the_fair_queue_table_exists_and_nothing_uses_it_before_w15(store):
    store.create_run(sample(), 'go')
    assert store.claim_next('A')
    assert 'ix_execution_jobs_queue' in {index['name'] for index in inspect(store.engine).get_indexes('execution_jobs')}
    with store.engine.connect() as connection:
        assert connection.execute(text('SELECT tenant_id, last_served_at, max_concurrent_runs FROM scheduler_tenants')).all() == []
