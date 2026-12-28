"""Reproduce the disclosed issues separately on the before-W07 build and HEAD."""
from pathlib import Path
import os,sys,tempfile,json
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree=sys.argv[1]
sys.path.insert(0,str(Path(tree).resolve()))
from backend.tests.test_parallel_accounting import database
from backend.tests.test_compiler import sample
from backend.app.accounting_state import zero_snapshot
from backend.app import approvals
from backend.app.storage import Store
from backend.app.main import create_app
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from sqlalchemy import text
for kind in ('sqlite','postgres'):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        for n in range(101):
            i=s.create_run(sample(),'ok')['id']
            assert s.claim_next('A')['id']==i
            prepared={'payload':{'body':'{}'},'connection_id':'c'}
            approvals.pause(s,i,'A',approvals.ApprovalPause('send','send','send',prepared),accounting=zero_snapshot())
            a=s.run(i)['approvals'][0]
            if n==100:break
            with s.engine.begin() as c:
                c.execute(text("update run_approvals set status='approved' where id=:a"),dict(a=a['id']))
                c.execute(text("update execution_jobs set status='queued' where run_id=:i"),dict(i=i))
            assert s.claim_next('worker')['id']==i and s.finish_run(i,'worker','failed',error='x')
        with s.engine.begin() as c:c.execute(text('update run_approvals set expires_at=0'))
        for _ in range(3):approvals.expire_pending(s)
        print(tree,kind,'review 101 after three sweeps',s.run(i)['approvals'][0]['status'])
        try:approvals.decide(s,i,'local',a['id'],a['digest'],'approve')
        except ValueError as exc:print('decision:',str(exc)[:45])
        s.engine.dispose()
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        i=s.create_run(sample(),'ok')['id']
        assert s.claim_next('worker')['id']==i
        s.release(i,'worker')
        good=s.create_run(sample(),'healthy')['id']
        token,cast=('NaN','text') if kind=='sqlite' else ('1e999','json')
        with s.engine.begin() as c:
            raw=c.scalar(text('select cast(data as text) from runs where id=:i'),dict(i=i))
            c.execute(text(f'update runs set data=cast(:v as {cast}) where id=:i'),dict(i=i,v=raw[:-1]+',"score":'+token+'}'))
            c.execute(text(f'update run_events set payload=cast(:v as {cast}) where run_id=:i'),dict(i=i,v='{"score":'+token+'}'))
        with TestClient(create_app(url,Fernet.generate_key(),auth_enabled=False,embedded_worker=False),raise_server_exceptions=False) as client:
            r=client.get('/api/runs/'+i)
            print(tree,kind,token,'detail',r.status_code,'null',r.status_code==200 and r.json()['score'] is None)
            for _ in range(2):
                try:print('claim', {i:'odd',good:'healthy'}[s.claim_next('worker')['id']])
                except Exception as exc:print('claim',type(exc).__name__)
            with s.engine.begin() as c:c.execute(text("update runs set status='failed'"))
            stream=client.get('/api/runs/'+i+'/events')
            print('event raw',next(line for line in stream.text.splitlines() if line.startswith('data: '))[:55])
        s.engine.dispose()
