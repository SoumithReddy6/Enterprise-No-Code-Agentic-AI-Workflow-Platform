"""Fail a pause with a held, cancelled, expired or reassigned lease. Also fail the terminal query itself."""
import asyncio,contextlib,json,logging,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree=sys.argv[1]
sys.path.insert(0,str(Path(tree).resolve()))
from cryptography.fernet import Fernet
from sqlalchemy import text,event
from sqlalchemy.orm import Session
from backend.app.storage import Store,RunRecord
from backend.app import approvals
from backend.app.worker import Worker
from backend.tests.test_platform_integration import write_flow
from backend.tests.test_parallel_accounting import database
from backend.tests.test_compiler import sample
from fastapi.testclient import TestClient
from backend.app.main import create_app
@contextlib.contextmanager
def setup(kind):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        try:yield s,url
        finally:s.engine.dispose()
def status(s,i):
    with s.engine.connect() as c:return c.scalar(text('select status from execution_jobs where run_id=:i'),dict(i=i))
lines=[]
class Log(logging.Handler):
    def emit(self,r):lines.append(json.loads(r.getMessage()))
logger=logging.getLogger('relay.journal')
logger.setLevel(logging.INFO);logger.addHandler(Log())
async def race(s,case):
    w=Worker(s,concurrency=1)
    conn=w.tools.save_connection(dict(name='Test',provider='http',endpoint='https://example.com'))
    flow=write_flow(conn['id']).model_dump()
    sends=[]
    async def forbidden(*a,**kw):
        sends.append(1)
        raise AssertionError('offline')
    w.tools.execute=w.tools.execute_prepared=forbidden
    i=s.create_run(flow,'{}',approval_required=True)['id']
    end=s.finish_run; pause=approvals.pause; seen=[]
    def expire(*a,**kw):
        if case in ('held','error'):raise RuntimeError('pause refused')
        if case=='cancelled':
            s.request_cancel(i)
            return pause(*a,**kw)
        with s.engine.begin() as c:c.execute(text('update execution_jobs set lease_until=0 where run_id=:i'),dict(i=i))
        seen.append('expired')
        if case=='taken':assert s.claim_next('new')['id']==i
        return pause(*a,**kw)
    def finish(*a,**kw):
        if case=='error':
            with s.engine.connect() as c:c.exec_driver_sql('select * from missing_fixture')
        result=end(*a,**kw); seen.append(result)
        return result
    s.finish_run=finish
    lines.clear()
    with patch.object(approvals,'pause',expire):
        try:await asyncio.wait_for(w.execute(s.claim_next(w.owner)),6)
        except Exception as e:
            if case!='error':raise
            seen.append(type(e).__name__)
    print(tree,kind,case,'hook/finish',seen,'stored',status(s,i),'journal',[(r['event'],r.get('status')) for r in lines if r['event'] in ('job.lease_lost','run.finish','approval.pause_failure')],'sends',len(sends))
    assert not sends
    relevant=[r['event'] for r in lines if r['event'] in ('job.lease_lost','run.finish','approval.pause_failure')]
    if tree=='head' and case!='error':
        assert relevant==['approval.pause_failure']+['job.lease_lost']*(case in ('expired','taken'))
for kind in ('sqlite','postgres'):
    for case in ('held','cancelled','expired','taken','error'):
        with setup(kind) as (s,url):asyncio.run(race(s,case))
