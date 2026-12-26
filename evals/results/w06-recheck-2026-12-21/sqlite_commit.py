"""A real SQLite reader can block COMMIT after UPDATE RETURNING has already run."""
from pathlib import Path
import sqlite3, os, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import event
from backend.tests.test_lease_clock import Store, Fernet, sample, database_clock, lease_until

os.environ['RELAY_LEASE_SECONDS']='5'
for how,wait in [('commit',.25),('commit',5.35),('rollback',5.35)]:
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(1) as pool:
        path=Path(d)/'jobs.db'
        s=Store('sqlite:///'+str(path),Fernet.generate_key())
        k=s.create_run(sample(),'go')['id']
        assert s.claim_next('A')['id']==k
        ready=threading.Event()
        thread=threading.get_ident()
        actions=[]
        @event.listens_for(s.engine,'before_cursor_execute')
        def statement(c,cur,sql,*args):
            if threading.get_ident()!=thread:
                assert 'UPDATE execution_jobs' in sql and 'RETURNING' in sql
                actions.append('UPDATE RETURNING')
        @event.listens_for(s.engine,'commit')
        def commit(c):
            if threading.get_ident()!=thread:
                actions.append('commit')
                ready.set()
        reader=sqlite3.connect(path)
        try:
            mode=reader.execute('PRAGMA journal_mode').fetchone()[0]
            reader.execute('BEGIN')
            previous=reader.execute('SELECT lease_until FROM execution_jobs').fetchone()[0]
            f=pool.submit(s.heartbeat,k,'A')
            assert ready.wait(2)
            start=time.monotonic()
            clock=lambda:reader.execute("SELECT unixepoch('now','subsec')").fetchone()[0]
            assert previous>clock()
            time.sleep(wait)
            assert not f.done()
            left_at_unlock=previous-clock()
            getattr(reader,how)()
            result=f.result(timeout=5)
            elapsed=time.monotonic()-start
        finally:
            reader.close()
        assert actions==['UPDATE RETURNING','commit']
        left=lease_until(s,k)-database_clock(s)
        claimed=s.claim_next('B')
        print('mode',mode,'reader',how,'commit elapsed',round(elapsed,3),'old lease at unlock',round(left_at_unlock,3),'actions',actions,'answer',result,'new remaining',round(left,3),'B acquired',bool(claimed and claimed['id']==k),flush=True)
        s.engine.dispose()
