"""W06 review fix: what a heartbeat answers after it waits for a locked job row.

Run from the repository root: PYTHONPATH=. python evals/results/w06-2026-12-21/review-fix/lock_wait.py
RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL. Output: lock-wait.txt.
"""
import pathlib, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session
from backend.tests.test_lease_clock import Fernet, Store, database, database_clock, lease_until, sample
LEASE = 3
migrations = threading.Lock()  # Alembic is not thread-safe
def probe(kind, wait, end):
    with tempfile.TemporaryDirectory() as d, database(kind, pathlib.Path(d)) as url:
        with migrations: s = Store(url, Fernet.generate_key())
        id = s.create_run(sample(), 'go')['id']; assert s.claim_next('A', LEASE)
        with ThreadPoolExecutor(1) as pool, Session(s.engine) as blocker:
            assert s._fence(blocker, id, 'A')
            f = pool.submit(s.heartbeat, id, 'A', LEASE); time.sleep(0.3); assert not f.done(), 'not blocked'
            time.sleep(wait - 0.3); getattr(blocker, end)(); answer = f.result(timeout=10)
        left = lease_until(s, id) - database_clock(s); s.engine.dispose()
        return f'{kind:8} lease {LEASE} s, wait {wait} s, {end:8} -> {answer!s:5} left {left:6.2f} s; the next heartbeat is due in {LEASE/3:.1f} s'
cases = [(k, w, e) for k in ('sqlite', 'postgres') for w in (3.4, 2.7) for e in ('rollback', 'commit')]
with ThreadPoolExecutor(8) as pool:
    for line in pool.map(lambda c: probe(*c), cases): print(line)
