"""Run from the pre-W06 or HEAD archive. Each case gets a fresh isolated DB or schema."""
import os, sys, tempfile, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy import text, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from cryptography.fernet import Fernet
from backend.app import storage
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

u=make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
assert (u.host,u.port)==('127.0.0.1',55433)
pre=sys.argv[1]=='pre'
def clock(kind):
    return "unixepoch('now','subsec')" if kind=='sqlite' else 'extract(epoch from clock_timestamp())'
def case(kind,mode,end,delay,paused=False,cancel=False):
    lease=1.0
    with tempfile.TemporaryDirectory() as d, database(kind,Path(d)) as url, ThreadPoolExecutor(1) as pool:
        s=storage.Store(url,Fernet.generate_key())
        key=s.create_run(sample(),'go')['id']
        assert s.claim_next('A',lease)['id']==key
        if cancel: assert s.request_cancel(key)=='running'
        def left(c):
            return float(c.scalar(text(f'SELECT lease_until - {clock(kind)} FROM execution_jobs')))
        main=threading.get_ident()
        actions=[]
        sql_start,committing=threading.Event(),threading.Event()
        @event.listens_for(s.engine,'before_cursor_execute')
        def query(c,cur,sql,*rest):
            if threading.get_ident()!=main:
                actions.append(sql)
                sql_start.set()
        @event.listens_for(s.engine,'commit')
        def commit(c):
            if threading.get_ident()!=main:
                actions.append('commit')
                committing.set()
        with Session(s.engine) as hold:
            if kind=='postgres':
                pid=hold.scalar(text('SELECT pg_backend_pid()'))
            if mode=='read':
                hold.execute(text('BEGIN'))
                hold.execute(text('SELECT run_id FROM execution_jobs')).all()
            elif mode=='select':
                hold.execute(text('SELECT run_id FROM execution_jobs FOR UPDATE')).all()
            elif mode=='defer':
                # A test-only deferred constraint trigger delays the physical commit after RETURNING.
                with s.engine.begin() as con:
                    con.execute(text(f"""CREATE FUNCTION wait_at_commit() RETURNS TRIGGER AS $$
                    BEGIN PERFORM pg_advisory_xact_lock({pid}); RETURN NEW; END;
                    $$ LANGUAGE plpgsql"""))
                    con.execute(text("""CREATE CONSTRAINT TRIGGER pause_renewal AFTER UPDATE ON execution_jobs
                    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION wait_at_commit()"""))
                hold.execute(text('SELECT pg_advisory_xact_lock(:pid)'),{'pid':pid})
            else:
                assert s._fence(hold,key,'A')
            frozen=SimpleNamespace(monotonic=lambda:1234.0,time=time.time,perf_counter=time.perf_counter)
            with patch.object(storage,'time',frozen if paused else time):
                f=pool.submit(s.heartbeat,key,'A',lease)
                assert sql_start.wait(3)
                if mode in ('read','defer'): assert committing.wait(3)
                if kind=='postgres':
                    deadline=time.monotonic()+3
                    with s.engine.connect() as obs:
                        while not obs.scalar(text('select exists(select from pg_stat_activity where :p=any(pg_blocking_pids(pid)))'),dict(p=pid)):
                            assert not f.done() and time.monotonic()<deadline
                            obs.rollback()
                            time.sleep(.005)
                assert left(hold)>0
                time.sleep(delay)
                assert not f.done()
                getattr(hold,end)()
                answer=f.result(timeout=5)
        with s.engine.connect() as con:
            remain=left(con)
        claimed=s.claim_next('B',lease) is not None
        if not pre:
            assert len(actions)==2 and actions[-1]=='commit' and actions[0].startswith('UPDATE execution_jobs') and 'RETURNING' in actions[0]
            if not paused: assert answer is (None if delay>=lease else cancel)
        print(kind,mode,end,'wait',delay,'paused',paused,'cancel',cancel,'return',answer,'left',round(remain,3),'B acquired',claimed,'SQL',len(actions)-1,'commits',actions.count('commit'),flush=True)
        s.engine.dispose()
kinds=[('sqlite','read'),('sqlite','update'),('postgres','update'),('postgres','select'),('postgres','defer')]
if not pre:
    for kind,mode in kinds:
        for delay in [1.2,.8]:
            for end in ['rollback','commit']:
                case(kind,mode,end,delay)
    for k,m in [('sqlite','read'),('postgres','defer')]:
        for delay in [.2,1.2]: case(k,m,'commit',delay,cancel=True)
for k,m in [('sqlite','read'),('postgres','update'),('postgres','defer')]:
    case(k,m,'rollback',1.2,paused=True)
