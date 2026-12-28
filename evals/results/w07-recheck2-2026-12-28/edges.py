"""Run once per archive. Inject faults only into isolated schemas and local files."""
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
ECHO = {'version': 1, 'name': 'Echo', 'nodes': [
    {'id': 'input', 'type': 'chat_input'}, {'id': 'out', 'type': 'response', 'inputs': {'text': 'input.message'}}],
    'edges': [{'id': 'a', 'source': 'input', 'target': 'out'}]}
@contextlib.contextmanager
def setup(kind):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        try:yield s,url
        finally:s.engine.dispose()
def check(fn):
    try:return fn()
    except Exception as e:return type(e).__name__+'/'+type(getattr(e,'orig',None)).__name__
def status(s,i):
    with s.engine.connect() as c:return c.scalar(text('select status from execution_jobs where run_id=:i'),dict(i=i))
lines=[]
class Log(logging.Handler):
    def emit(self,r):lines.append(json.loads(r.getMessage()))
logger=logging.getLogger('relay.journal')
logger.setLevel(logging.INFO);logger.addHandler(Log())
async def race(s,case):
    w=Worker(s,concurrency=1)
    flow=ECHO
    if case=='pause':
        conn=w.tools.save_connection(dict(name='Test',provider='http',endpoint='https://example.com'))
        flow=write_flow(conn['id']).model_dump()
    sends=[]
    async def forbidden(*a,**kw):
        sends.append(1)
        raise AssertionError('offline')
    w.tools.execute=w.tools.execute_prepared=forbidden
    i=s.create_run(flow,'{}',approval_required=case=='pause')['id']
    end=s.finish_run; pause=approvals.pause; seen=[]
    def expire(*a,**kw):
        with s.engine.begin() as c:c.execute(text('update execution_jobs set lease_until=0 where run_id=:i'),dict(i=i))
        seen.append('expired')
        return pause(*a,**kw)
    def finish(*a,**kw):
        if case=='cancel':seen.append(s.request_cancel(i))
        result=end(*a,**kw); seen.append(result)
        return result
    s.finish_run=finish
    lines.clear()
    with patch.object(approvals,'pause',expire):
        await asyncio.wait_for(w.execute(s.claim_next(w.owner)),6)
    print(tree,kind,case,'hook/finish',seen,'stored',status(s,i),'journal',[(r['event'],r.get('status')) for r in lines if r['event'] in ('job.lease_lost','run.finish','approval.pause_failure')],'sends',len(sends))
    assert not sends
for kind in ('sqlite','postgres'):
    for case in ('pause','cancel'):
        with setup(kind) as (s,url):asyncio.run(race(s,case))
    with setup(kind) as (s,url):
        i=s.create_run(ECHO,'hello')['id']
        assert s.claim_next('A')['id']==i and s.finish_run(i,'A','success',output='a\0b')
        print(tree,kind,'healthy NUL output, list vs detail',check(lambda:repr(s.runs()[0]['output'])),repr(s.run(i)['output']))
    for mode in (['cancel'] if tree=='old' else ['cancel','limit']):
        with setup(kind) as (s,url):
            i=s.create_run(sample(),'first')['id']
            j=s.create_run(sample(),'healthy',tenant_id='other')['id']
            with Session(s.engine) as t:
                row=t.get(RunRecord,i)
                row.data={**row.data,'truncated':True,'truncation_source':'a\0b' if kind=='postgres' else 'a\ud800b'}
                if mode=='limit':t.execute(text('update execution_jobs set attempts=99 where run_id=:i'),dict(i=i))
                t.commit()
            def action():
                if mode=='cancel':return s.request_cancel(i)
                r=s.claim_next('A')
                return 'healthy' if r and r['id']==j else 'other'
            print(tree,kind,'source',mode,[check(action) for _ in range(2)],status(s,i),status(s,j))
    with setup(kind) as (s,url):
        i=s.create_run(sample(),'hello')['id']
        raw='{"id":"'+i+'","output":"stale","bad":'+'1'*5000+'}'
        with s.engine.begin() as c:c.execute(text('update runs set data=cast(:v as '+('json' if kind=='postgres' else 'text')+') where id=:i'),dict(i=i,v=raw))
        with TestClient(create_app(url,Fernet.generate_key(),auth_enabled=False,embedded_worker=False),raise_server_exceptions=False) as cl:
            def result(path):
                r=cl.get('/api/runs'+path)
                if r.status_code!=200:return r.status_code
                d=r.json() if path else r.json()[0]
                return (r.status_code,d.get('output'),bool(d.get('error')))
            print(tree,kind,'5000 digit integer list/detail',result(''),result('/'+i),'claim',check(lambda:bool(s.claim_next('A'))),'after',result(''),result('/'+i))
with setup('postgres') as (s,url):
    i=s.create_run(sample(),'healthy')['id']
    seen=[]
    def fault(conn,cursor,sql,params,*args):
        if not seen and 'FROM runs' in sql:
            seen.append(1)
            return 'SELECT 1/0',{}
        return sql,params
    def report(ctx):seen.append(ctx.original_exception.sqlstate)
    event.listen(s.engine,'before_cursor_execute',fault,retval=True)
    event.listen(s.engine,'handle_error',report)
    print(tree,'PG injected division by zero, list returned healthy?',check(lambda:s.runs()[0]['id']==i),'server',seen)
