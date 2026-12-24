"""A local clock stand-in varies only the duration seen by storage. The SQL clock is real."""
import os,tempfile,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy.engine import make_url
from sqlalchemy import event
from backend.app import storage
from backend.tests.test_lease_clock import Store, Fernet, database, sample
url=make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
assert (url.host,url.port)==('127.0.0.1',55433)
for kind in ['sqlite','postgres']:
    with tempfile.TemporaryDirectory() as d,database(kind,Path(d)) as url:
        s=Store(url,Fernet.generate_key())
        k=s.create_run(sample(),'go')['id']
        s.claim_next('A',lease_seconds=5)
        actions=[]
        event.listen(s.engine,'before_cursor_execute',lambda conn,cur,sql,*args:actions.append(sql.split()[0]))
        event.listen(s.engine,'commit',lambda conn:actions.append('commit'))
        for owner,elapsed,cancel in [('B',0,False),('A',4.999,False),('A',5,False),('A',5.001,False),('A',4.999,True),('A',5,True)]:
            if cancel: s.request_cancel(k)
            actions.clear()
            times=iter((0,elapsed))
            def tick():
                actions.append('clock')
                return next(times)
            local=SimpleNamespace(monotonic=tick,time=time.time,perf_counter=time.perf_counter)
            with patch.object(storage,'time',local):
                answer=s.heartbeat(k,owner,5)
            expected=None if owner!='A' or elapsed>=5 else cancel
            print(kind,owner,elapsed,'cancel',cancel,'answer',answer,'order',actions)
            assert answer is expected and actions==['clock','UPDATE','commit']+(['clock'] if owner=='A' else [])
        s.engine.dispose()
