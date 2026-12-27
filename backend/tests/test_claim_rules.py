"""W07: what the claim decides before a worker runs anything (docs/specs/concurrency.md section 2.3).

The claim counts attempts, stops a run that kills its worker every time (DEF-04), finishes a run
whose cancel no worker read (DEF-05) and skips a job that has no run (DEF-07). Those three tests
moved here from backend/tests/defects/.

Every test runs on SQLite and on PostgreSQL with both claim strategies. PostgreSQL cases run only
with RELAY_TEST_POSTGRES_URL, each in a temporary schema.

A run whose saved document is not a JSON object, or on SQLite not JSON at all, must not stop the
queue, the run list or the approval sweep (docs/reviews/W07-review-2026-12-26.md, R3 and C1).
"""
import contextlib
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text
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


# --------------------------------------------------------------------------- damaged documents (R3, C1)

# The stored text of runs.data. PostgreSQL refuses text that is not JSON; SQLite keeps any text.
DAMAGE = {'list': b'["x"]', 'null': b'null', 'string': b'"x"', 'not-json': b'{"status": ', 'not-utf8': b'{"output": "\xff"}'}
DAMAGED = [pytest.param(configuration, form, id=f'{configuration}-{form}')
           for configuration in ('sqlite', 'postgres-cas', 'postgres-skip_locked') for form in DAMAGE
           if configuration == 'sqlite' or not form.startswith('not-')]
damaged = pytest.mark.parametrize('store,form', DAMAGED, indirect=['store'])
NO_RESUME = ('The saved state of this run could not be read. This run may have performed an external write before its '
             'step completed. Check the external result, then start a new run instead of resuming.')


def on_sqlite(store):
    return store.engine.dialect.name == 'sqlite'


def damage(store, id, form, column='data'):
    value = "CAST(X'%s' AS TEXT)" % DAMAGE[form].hex() if on_sqlite(store) else "'%s'" % DAMAGE[form].decode()
    with store.engine.begin() as connection:
        connection.exec_driver_sql(f"UPDATE runs SET {column} = {value} WHERE id = '{id}'")


def stored(store, id):
    """The bytes of the saved document, read without a JSON parser."""
    kind = 'CAST(data AS BLOB)' if on_sqlite(store) else 'CAST(data AS TEXT)'
    with store.engine.connect() as connection:
        value = connection.execute(text(f'SELECT {kind} FROM runs WHERE id=:id'), {'id': id}).scalar_one()
    return value if isinstance(value, bytes) else value.encode()


def run_row(store, id):
    with store.engine.connect() as connection:
        return connection.execute(text('SELECT status FROM runs WHERE id=:id'), {'id': id}).scalar_one()


def assert_closed_as_damaged(store, id, form, status):
    assert_job_is_closed(store, id, status)
    assert run_row(store, id) == status
    assert stored(store, id) == DAMAGE[form], 'the original data must stay for a person who repairs it'
    last = store.run_events(id)[-1]
    assert (last['status'], last['reason']) == (status, 'unreadable')


def journal_lines(caplog, event):
    return [row for row in (json.loads(record.getMessage()) for record in caplog.records if record.name == 'relay.journal') if row['event'] == event]


@contextlib.contextmanager
def failing_sql(store, *parts):
    """Every statement that contains one of `parts` fails, as with a lost connection."""
    def refuse(connection, cursor, statement, *args):
        if any(part in statement for part in parts):
            raise OperationalError(statement, {}, Exception('the connection was lost'))
    event.listen(store.engine, 'before_cursor_execute', refuse)
    try: yield
    finally: event.remove(store.engine, 'before_cursor_execute', refuse)


@contextlib.contextmanager
def api(store):
    """The real application on the database of `store`; its routes read with their own Store."""
    from backend.app.main import create_app
    app = create_app(store.engine.url.render_as_string(hide_password=False), Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
    with TestClient(app, raise_server_exceptions=False) as client: yield client


@damaged
def test_a_damaged_run_is_closed_and_the_run_behind_it_is_claimed(store, form, caplog):
    """R3, C1: the claim raised on each call, so the damaged run stayed first and nothing else ran."""
    broken, healthy = (store.create_run(sample(), 'go')['id'] for _ in range(2))
    damage(store, broken, form)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        try: taken = store.claim_next('worker')
        except Exception as exc: pytest.fail(f'R3: claim_next raised {type(exc).__name__} and the healthy run stays queued')
    assert taken and taken['id'] == healthy
    assert_closed_as_damaged(store, broken, form, 'failed')
    error_type = {'not-json': 'JSONDecodeError', 'not-utf8': 'UnicodeDecodeError'}.get(form, 'TypeError')
    assert [(row['run_id'], row['tenant'], row['error_type']) for row in journal_lines(caplog, 'job.unreadable')] == [(broken, 'local', error_type)]
    assert store.claim_next('later') is None


@pytest.mark.parametrize('before,status', [('cancelled', 'cancelled'), ('over the limit', 'failed'), ('its worker died', 'failed')])
@damaged
def test_a_damaged_run_is_closed_before_every_other_decision(store, form, before, status, caplog):
    """The cancel and the attempt limit write to the document too, so neither may see a damaged one."""
    broken = store.create_run(sample(), 'go')['id']
    assert store.claim_next('dead-worker')
    if before == 'cancelled': assert store.request_cancel(broken) == 'running'
    if before == 'over the limit':
        with store.engine.begin() as connection: connection.execute(text('UPDATE execution_jobs SET attempts=:n'), {'n': LIMIT})
    worker_dies(store, broken)
    damage(store, broken, form)
    healthy = store.create_run(sample(), 'go')['id']
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        assert store.claim_next('worker')['id'] == healthy
    assert_closed_as_damaged(store, broken, form, status)
    assert [row['run_id'] for row in journal_lines(caplog, 'job.unreadable')] == [broken]
    assert not journal_lines(caplog, 'run.finish'), 'one end, one line'


@pytest.mark.parametrize('store', ['sqlite'], indirect=True)
def test_a_damaged_accounting_column_does_not_stop_the_queue(store):
    """Only SQLite can hold it. The column loads with the run, so it stopped the claim in the same way."""
    broken, healthy = (store.create_run(sample(), 'go')['id'] for _ in range(2))
    damage(store, broken, 'not-json', column='accounting')
    assert store.claim_next('worker')['id'] == healthy
    assert_job_is_closed(store, broken, 'failed')


def test_a_database_error_while_the_run_is_read_is_not_damage(store):
    """The claim raises and rolls back. The run keeps its place and its attempts."""
    id = store.create_run(sample(), 'go')['id']
    with failing_sql(store, 'SELECT runs.'), pytest.raises(OperationalError): store.claim_next('A')
    assert (job(store, id)['status'], job(store, id)['attempts']) == ('queued', 0) and run_row(store, id) == 'queued'
    # The second read of SQLite must not hide the first error when the document is good.
    with failing_sql(store, 'runs.data AS runs_data'), pytest.raises(OperationalError): store.claim_next('A')
    assert (job(store, id)['status'], job(store, id)['attempts']) == ('queued', 0)
    assert store.claim_next('A')['id'] == id


def fail_the_first_full_read(patch, error):
    real, failed = Session.get, []

    def get(self, entity, *args, **options):
        if entity is RunRecord and not failed:
            failed.append(entity)
            raise error
        return real(self, entity, *args, **options)
    patch.setattr(Session, 'get', get)


def test_a_lack_of_memory_while_the_run_is_read_is_not_damage(store, monkeypatch):
    """Another worker can have the memory for a large run, so the claim must not end the run."""
    id = store.create_run(sample(), 'go')['id']
    with monkeypatch.context() as patch:
        fail_the_first_full_read(patch, MemoryError())
        with pytest.raises(MemoryError): store.claim_next('A')
    assert (job(store, id)['status'], job(store, id)['attempts']) == ('queued', 0)
    assert store.claim_next('A')['id'] == id


def test_a_document_that_is_nested_too_deep_is_damage(store, monkeypatch):
    """Python 3.12 raises RecursionError for some thousand levels; Python 3.14 reads them. Each call would raise."""
    broken, healthy = (store.create_run(sample(), 'go')['id'] for _ in range(2))
    with monkeypatch.context() as patch:
        fail_the_first_full_read(patch, RecursionError())
        assert store.claim_next('A')['id'] == healthy
    assert_job_is_closed(store, broken, 'failed')


def test_more_damaged_runs_than_one_pick_do_not_hide_a_run(store):
    for _ in range(25): damage(store, store.create_run(sample(), 'go')['id'], 'list')
    healthy = store.create_run(sample(), 'go')['id']
    taken = store.claim_next('worker')
    assert taken and taken['id'] == healthy


@damaged
def test_a_cancel_of_a_damaged_run_that_a_worker_holds(store, form):
    """The worker sees the request. When that worker is dead, the next claim ends the run as cancelled."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A')['id'] == id
    damage(store, id, form)
    assert store.request_cancel(id) == 'running'
    assert store.cancel_requested(id, 'A') and job(store, id)['status'] == 'running'
    worker_dies(store, id)
    assert store.claim_next('B') is None
    assert_closed_as_damaged(store, id, form, 'cancelled')


@damaged
def test_the_run_list_the_page_the_cancel_and_the_resume_of_a_damaged_run(store, form):
    broken, healthy = (store.create_run(sample(), 'go')['id'] for _ in range(2))
    assert store.claim_next('A')['id'] == broken and store.claim_next('B')['id'] == healthy
    assert store.finish_run(healthy, 'B', 'success', output='the answer')
    store.release(broken, 'A')
    damage(store, broken, form)
    with api(store) as client:
        for path in ('/api/runs', '/api/runs/page'):
            response = client.get(path)
            assert response.status_code == 200, f'{path} answers {response.status_code} for every run'
            rows = response.json() if path == '/api/runs' else response.json()['items']
            assert [row['id'] for row in rows] == [healthy, broken]
            assert (rows[0]['status'], rows[0]['output'], rows[0]['error']) == ('success', 'the answer', '') and rows[0]['finished_at']
            assert (rows[1]['status'], rows[1]['name'], rows[1]['output'], rows[1]['error']) == ('queued', sample()['name'], '', NO_RESUME)
            assert set(rows[0]) == set(rows[1]) and rows[1]['created_at'] and rows[1]['truncated'] is False
        page = client.get(f'/api/runs/{broken}')
        assert page.status_code == 200, page.text
        assert (page.json()['status'], page.json()['error'], page.json()['output']) == ('queued', NO_RESUME, '')
        assert page.json()['workflow'] == {'name': sample()['name'], 'nodes': [], 'edges': []} and page.json()['created_at']
        assert [event['status'] for event in page.json()['events']] == ['running']
        cancelled = client.post(f'/api/runs/{broken}/cancel')
        assert (cancelled.status_code, cancelled.json()) == (200, {'status': 'cancelled'})
        assert_closed_as_damaged(store, broken, form, 'cancelled')
        again = client.post(f'/api/runs/{broken}/cancel')
        assert (again.status_code, again.json()) == (200, {'status': 'cancelled'})
        # I7: nobody can read whether a write was sent, so the run must not start again.
        resumed = client.post(f'/api/runs/{broken}/resume')
        assert (resumed.status_code, resumed.json()) == (409, {'detail': NO_RESUME})
        assert client.get(f'/api/runs/{broken}').json()['status'] == 'cancelled'
    with pytest.raises(ValueError, match='could not be read'): store.resume_run(broken)
    assert_closed_as_damaged(store, broken, form, 'cancelled')
    assert store.claim_next('later') is None


@damaged
def test_a_damaged_run_belongs_to_its_tenant(store, form):
    id = store.create_run(sample(), 'go', tenant_id='one')['id']
    damage(store, id, form)
    for call in (store.run, store.request_cancel, store.resume_run):
        with pytest.raises(KeyError): call(id, 'two')
    assert store.runs('two') == [] and [row['id'] for row in store.runs('one')] == [id]
    assert job(store, id)['status'] == 'queued'


def test_the_run_list_does_not_hide_a_database_error(store):
    """A lost connection is not a damaged run. A document that only the JSON functions of SQLite refuse is good."""
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A') and store.finish_run(id, 'A', 'success', output='the answer')
    with failing_sql(store, 'FROM runs'), pytest.raises(OperationalError): store.runs()
    if on_sqlite(store):
        with failing_sql(store, 'JSON_EXTRACT'): row = store.runs()[0]
        assert (row['id'], row['status'], row['output'], row['error']) == (id, 'success', 'the answer', '') and row['finished_at']


def waits_for_approval(store):
    id = store.create_run(sample(), 'go')['id']
    assert store.claim_next('A')['id'] == id
    return id, pause(store, id, 'A')


def approval_status(store, approval):
    with store.engine.connect() as connection:
        return connection.execute(text('SELECT status FROM run_approvals WHERE id=:id'), {'id': approval['id']}).scalar_one()


@damaged
def test_an_expired_approval_of_a_damaged_run_does_not_stop_the_sweep(store, form, caplog):
    """The worker calls expire_pending before each claim. When it raised, no run started again."""
    (broken, first), (other, second) = waits_for_approval(store), waits_for_approval(store)
    damage(store, broken, form)
    with store.engine.begin() as connection: connection.execute(text('UPDATE run_approvals SET expires_at=0'))
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        try: approvals.expire_pending(store)
        except Exception as exc: pytest.fail(f'the sweep raised {type(exc).__name__}, so the worker cannot claim')
    assert_closed_as_damaged(store, broken, form, 'cancelled')
    assert approval_status(store, first) == approval_status(store, second) == 'expired'
    assert store.run(other)['status'] == 'cancelled' and 'Approval expired' in store.run(other)['error']
    assert [row['run_id'] for row in journal_lines(caplog, 'job.unreadable')] == [broken]
    assert {(row['run_id'], row['tenant']) for row in journal_lines(caplog, 'approval.expired')} == {(broken, 'local'), (other, 'local')}


@damaged
def test_a_decision_on_a_damaged_run_is_refused(store, form):
    id, approval = waits_for_approval(store)
    damage(store, id, form)
    with api(store) as client:
        for action in ('approve', 'reject'):
            response = client.post(f'/api/runs/{id}/{action}', json={'approval_id': approval['id'], 'digest': approval['digest']})
            assert (response.status_code, response.json()) == (409, {'detail': NO_RESUME})
        assert approval_status(store, approval) == 'pending' and job(store, id)['status'] == 'awaiting_approval'
        assert stored(store, id) == DAMAGE[form]
        # The person can still end the run, and its approval ends with it.
        assert client.post(f'/api/runs/{id}/cancel').json() == {'status': 'cancelled'}
    assert approval_status(store, approval) == 'cancelled'
    assert_closed_as_damaged(store, id, form, 'cancelled')


@damaged
def test_an_approved_action_of_a_damaged_run_is_never_used(store, form):
    id, approval = waits_for_approval(store)
    approve(store, id, approval)
    damage(store, id, form)
    assert store.claim_next('worker') is None
    assert approval_status(store, approval) == 'cancelled'
    assert_closed_as_damaged(store, id, form, 'failed')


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
