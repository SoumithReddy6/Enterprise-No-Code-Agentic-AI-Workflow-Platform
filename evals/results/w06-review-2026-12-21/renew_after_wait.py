"""Run from each scratch archive with PYTHONPATH=. and the W06 lease-clock test helper."""
from pathlib import Path
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from backend.tests.test_lease_clock import database, Store, Fernet, sample
url = make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
assert url.host=='127.0.0.1' and url.port==55433
os.environ['RELAY_LEASE_SECONDS']='5'
with database('postgres',Path.cwd()) as db, ThreadPoolExecutor(1) as pool:
    s = Store(db,Fernet.generate_key())
    # Parent does not read the setting, so pass 5 explicitly there.
    kwargs = {} if hasattr(s,'lease_seconds') else {'lease_seconds':5}
    print('lease source', 'explicit parent override' if kwargs else 'RELAY_LEASE_SECONDS')
    key=s.create_run(sample(),'go')['id']
    assert s.claim_next('A',**kwargs)['id']==key
    with Session(s.engine) as hold, s.engine.connect() as obs:
        assert s._fence(hold,key,'A')
        pid=hold.scalar(text('SELECT pg_backend_pid()'))
        def remaining():
            return float(obs.scalar(text('SELECT lease_until - extract(epoch FROM clock_timestamp()) FROM execution_jobs WHERE run_id=:key'),dict(key=key)))
        future=pool.submit(s.heartbeat,key,'A',**kwargs)
        end=monotonic()+9
        while not obs.scalar(text('select exists(select 1 from pg_stat_activity where :pid=any(pg_blocking_pids(pid)))'),dict(pid=pid)):
            assert monotonic()<end and not future.done()
            obs.rollback()
            sleep(.01)
        assert remaining()>0
        print('remaining when heartbeat blocked',round(remaining(),3))
        while remaining()>-.4:
            assert not future.done() and monotonic()<end
            sleep(.02)
        print('remaining before rollback',round(remaining(),3))
        hold.rollback()
        print('heartbeat return',future.result(timeout=3))
        print('remaining immediately after',round(remaining(),3))
        taken = s.claim_next('B',**kwargs)
        print('immediate competing claim acquired same job',bool(taken and taken['id']==key))
    s.engine.dispose()
