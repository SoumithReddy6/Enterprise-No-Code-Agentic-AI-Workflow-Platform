"""Exercise each single heartbeat guard, plus both, under a database lock."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os,sys,tempfile,time,threading
from urllib.parse import urlparse
from sqlalchemy import event,text
from cryptography.fernet import Fernet
from types import SimpleNamespace
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from backend.tests.test_claim_rules import database,sample,Store,job
from backend.app import storage
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
for kind in ('sqlite','postgres'):
 with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url,ThreadPoolExecutor(1) as pool:
    s=Store(url,Fernet.generate_key())
    for case in ['rollback','commit','slow commit','frozen commit']:
        i=s.create_run(sample(),'go')['id']
        assert s.claim_next('holder',4)['id']==i
        old=storage.time
        if case!='slow commit':storage.time=SimpleNamespace(monotonic=lambda:0,time=time.time)
        entered=threading.Event()
        ops=[]
        def spy(conn,cursor,stmt,*args):
            ops.append(stmt.split()[0])
            entered.set()
        def commit(conn):
            if conn is lock:return
            ops.append('COMMIT')
            if case.endswith(' commit'):time.sleep(.7)
        with s.engine.connect() as lock:
            if not case.endswith(' commit'):
                if kind=='sqlite':lock.exec_driver_sql('BEGIN IMMEDIATE')
                else:lock.execute(text('select run_id from execution_jobs where run_id=:i for update'),{'i':i})
            event.listen(s.engine,'before_cursor_execute',spy)
            event.listen(s.engine,'commit',commit)
            try:
                result=pool.submit(s.heartbeat,i,'holder',.45)
                assert entered.wait(3)
                if not case.endswith(' commit'):
                    time.sleep(.7)
                    assert not result.done()
                    if case=='commit':lock.commit()
                    else:lock.rollback()
                answer=result.result(timeout=4)
            finally:
                storage.time=old
                event.remove(s.engine,'before_cursor_execute',spy)
                event.remove(s.engine,'commit',commit)
        assert ops==['UPDATE','COMMIT']
        live=s.finish_run(i,'holder','success')
        if not live:
            assert s.claim_next('replacement')['id']==i and s.finish_run(i,'replacement','success')
        print(Path(sys.argv[1]).name,kind,case,'answer',answer,'finish fence',live,'heartbeat SQL',ops)
    s.engine.dispose()
