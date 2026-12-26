"""Run in HEAD with PYTHONPATH=. One controlled contention case at a time."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, get_ident
from time import sleep, monotonic
from tempfile import TemporaryDirectory
import os
from sqlalchemy import text, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from backend.tests.test_lease_clock import database, Store, Fernet, sample, lease_until, database_clock
u=make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
assert (u.host,u.port)==('127.0.0.1',55433)

def check(db, delay, end, cancel=False):
    lease=3
    with TemporaryDirectory() as d, database(db,Path(d)) as url, ThreadPoolExecutor(1) as pool:
        s=Store(url,Fernet.generate_key())
        key=s.create_run(sample(),'go')['id']
        assert s.claim_next('A',lease)['id']==key
        if cancel:
            assert s.request_cancel(key)=='running'
        started=Event()
        trace=[]
        main=get_ident()
        @event.listens_for(s.engine,'before_cursor_execute')
        def execute(conn,cursor,statement,*rest):
            if get_ident()!=main:
                trace.append(statement)
                started.set()
        @event.listens_for(s.engine,'commit')
        def commit(conn):
            if get_ident()!=main:
                trace.append('commit')
        with Session(s.engine) as hold:
            if end=='select_commit':
                hold.execute(text('select run_id from execution_jobs where run_id=:k for update'),{'k':key}).all()
            else:
                assert s._fence(hold,key,'A')
            if end=='handoff':
                hold.execute(text("update execution_jobs set owner='B' where run_id=:k"),{'k':key})
            pid=hold.scalar(text('select pg_backend_pid()')) if db=='postgres' else None
            began=monotonic()
            f=pool.submit(s.heartbeat,key,'A',lease)
            assert started.wait(2)
            if pid:
                with s.engine.connect() as c:
                    while not c.scalar(text('select exists(select from pg_stat_activity where :p=any(pg_blocking_pids(pid)))'),{'p':pid}):
                        assert monotonic()-began<2
                        c.rollback()
                        sleep(.01)
            assert database_clock(s)<lease_until(s,key)
            sleep(max(0,delay-(monotonic()-began)))
            assert not f.done()
            if end=='rollback':
                hold.rollback()
            else:
                hold.commit()
        result=f.result(timeout=5)
        left=lease_until(s,key)-database_clock(s)
        assert len(trace)==2 and trace[1]=='commit' and trace[0].startswith('UPDATE execution_jobs') and 'RETURNING' in trace[0]
        taken=s.claim_next('C') is not None
        print(db,delay,end,'cancel',cancel,'result',result,'left',round(left,3),'immediate claim',taken,'1 UPDATE RETURNING, 1 commit',flush=True)
        expected=None if delay>lease or end=='handoff' else cancel
        assert result is expected and taken==(delay>lease)
        s.engine.dispose()

for db in ['sqlite','postgres']:
    for delay in [3.4,2.7]:
        for end in ['rollback','commit']:
            check(db,delay,end)
    check(db,.3,'handoff')
    check(db,.3,'rollback',True)
    check(db,3.4,'rollback',True)
check('postgres',2.7,'select_commit')
