"""Run with PYTHONPATH=. in an archive with the two W06 test modules. Throwaway PostgreSQL only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep, monotonic
import os
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from backend.tests.test_lease_clock import Store, database, sample, Fernet
url = make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
assert url.host == '127.0.0.1' and url.port == 55433

def probe(op, outcome, lease):
    with database('postgres', Path.cwd()) as db, ThreadPoolExecutor(1) as pool:
        store = Store(db, Fernet.generate_key())
        key = store.create_run(sample(), 'go')['id']
        store.claim_next('A', lease_seconds=lease)
        def call():
            if op == 'event':
                return store.worker_event(key, 'A', {'kind':'node','node_id':'input','status':'running'})
            if op == 'marker':
                store.mark_write(key,'A','attempt')
                return 'accepted'
            return store.heartbeat(key,'A',lease_seconds=5)
        # Same transaction shape as run_tenant, which rolls back its fence on session close.
        with Session(store.engine) as hold, store.engine.connect() as observer:
            assert store._fence(hold,key,'A')
            pid = hold.scalar(text('select pg_backend_pid()'))
            def remaining():
                return float(observer.scalar(text('select lease_until - extract(epoch from clock_timestamp()) from execution_jobs where run_id=:k'),dict(k=key)))
            f = pool.submit(call)
            end = monotonic()+8
            while not observer.scalar(text('select exists (select 1 from pg_stat_activity where :pid = any(pg_blocking_pids(pid)))'),dict(pid=pid)):
                assert monotonic() < end and not f.done()
                observer.rollback()
                sleep(.01)
            blocked = remaining()
            assert blocked > 0
            while remaining() > -.15:
                assert monotonic() < end and not f.done()
                sleep(.02)
            released = remaining()
            if outcome == 'handoff':
                hold.execute(text("UPDATE execution_jobs SET owner='B',lease_until=extract(epoch from clock_timestamp())+5 WHERE run_id=:k"),dict(k=key))
                hold.commit()
            else:
                hold.rollback()
            result = f.result(timeout=3)
            after = remaining()
            marked = 'attempt' in store.run(key).get('write_nodes',[])
            print(f'{op} {outcome} lease={lease}s | remaining when blocked {blocked:+.3f}s | at unlock {released:+.3f}s | result {result!r} | remaining after {after:+.3f}s | marker saved {marked}',flush=True)
        store.engine.dispose()

for op in ('event','heartbeat'):
    probe(op,'handoff',1)
    probe(op,'rollback',1)
probe('marker','rollback',1)
probe('heartbeat','rollback',5)
