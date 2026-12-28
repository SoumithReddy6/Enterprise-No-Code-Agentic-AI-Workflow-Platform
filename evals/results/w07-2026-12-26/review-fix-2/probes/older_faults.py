"""Faults that this fix found and did not change. Run from the source tree of each side, with RELAY_TEST_POSTGRES_URL.

1. The approval sweep reads 100 rows. 100 failed runs with an approved but unused review fill them.
2. The HTTP run page of a document with NaN (SQLite; PostgreSQL refuses NaN).
3. Half of a surrogate pair in the output or in the error of a run.
"""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy import text
from backend.app import approvals
from backend.app.storage import Store
from backend.tests.test_claim_rules import api, approval_status, sample, waits_for_approval
from backend.tests.test_parallel_accounting import database


def answers(store, id):
    with api(store) as client:
        try: store.run(id); read = 'reads it'
        except Exception as exc: read = type(exc).__name__
        return f"HTTP list {client.get('/api/runs').status_code}, HTTP page {client.get('/api/runs/' + id).status_code}, store.run {read}"


for kind in ('sqlite', 'postgres'):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        store = Store(url, Fernet.generate_key())
        for _ in range(100):
            id, approval = waits_for_approval(store)
            with store.engine.begin() as c:
                c.execute(text("UPDATE run_approvals SET status = 'approved' WHERE id = :id"), {'id': approval['id']})
                c.execute(text("UPDATE execution_jobs SET status = 'queued' WHERE run_id = :id"), {'id': id})
            assert store.claim_next('w')['id'] == id
            store.finish_run(id, 'w', 'failed', error='x')
        id, approval = waits_for_approval(store)
        with store.engine.begin() as c: c.execute(text('UPDATE run_approvals SET expires_at = 0'))
        for _ in range(3): approvals.expire_pending(store)
        print(f'{kind:8} | 100 failed runs with an approved, unused review | the later expired review is {approval_status(store, approval)} after 3 sweeps')
        store.engine.dispose()
    for name, field, value in (('NaN', 'score', 'NaN'), ('half of a surrogate pair in output', 'output', '"\\ud83d"'), ('half of a surrogate pair in error', 'error', '"\\ud83d"')):
        if kind == 'postgres' and name == 'NaN': continue
        with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
            store = Store(url, Fernet.generate_key())
            id = store.create_run(sample(), 'go')['id']
            with store.engine.begin() as c:
                raw = json.dumps(json.loads(c.execute(text('SELECT CAST(data AS TEXT) FROM runs')).scalar_one()) | {field: '@'}).replace('"@"', value)
                c.execute(text(f"UPDATE runs SET data = {':d' if kind == 'sqlite' else 'CAST(:d AS JSON)'}"), {'d': raw})
            print(f'{kind:8} | {name} | {answers(store, id)}')
            store.engine.dispose()
