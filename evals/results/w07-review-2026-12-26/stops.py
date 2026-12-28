"""Run as a standalone scratch process. Signals target this process only. Network sends are stubbed."""
import os,sys,asyncio,tempfile,threading,signal
from pathlib import Path
from urllib.parse import urlparse
from cryptography.fernet import Fernet
from sqlalchemy.exc import OperationalError
sys.path.insert(0,str(Path('head').resolve()))
from backend.tests.test_claim_rules import database,Store,job,sample,worker_dies
from backend.tests.test_platform_integration import write_flow
from backend.app.worker import Worker,serve_until_stopped
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
async def case(s,mode,fault):
    w=Worker(s,concurrency=1)
    started,go=threading.Event(),threading.Event()
    calls=[]
    if mode=='write':
        conn=w.tools.save_connection(dict(name='API',provider='http',endpoint='https://example.com'))
        i=s.create_run(write_flow(conn['id']).model_dump(),'{}')['id']
        async def held(*args,**kw):
            calls.append(1)
            started.set()
            await asyncio.Event().wait()
        w.tools.execute=held
    else:
        i=s.create_run(sample(),'go')['id']
        claim=s.claim_next
        def delayed(*args):
            result=claim(*args)
            started.set()
            assert go.wait(12)
            return result
        s.claim_next=delayed
    release=s.release
    attempts=[]
    def inject(*args):
        attempts.append(1)
        if fault:raise OperationalError('release',{},Exception('injected'))
        return release(*args)
    s.release=inject
    task=asyncio.create_task(serve_until_stopped(w))
    assert await asyncio.to_thread(started.wait,8),s.run(i)['status']
    os.kill(os.getpid(),signal.SIGTERM)
    if mode=='claim':
        await asyncio.sleep(.05)
        os.kill(os.getpid(),signal.SIGTERM)
        await asyncio.sleep(.05)
        go.set()
    await asyncio.wait_for(task,5)
    rec=job(s,i)
    assert len(attempts)==1 and rec['attempts']==1
    print(kind,mode,'release fault',fault,'serve returned normally, job',rec['status'],'attempts',rec['attempts'],flush=True)
    if fault:
        assert rec['status']=='running' and not s.claim_next('early')
        worker_dies(s,i)
    else:assert rec['status']=='queued'
    if mode=='write':
        assert s.run(i)['write_nodes']==['tool']
        await w.execute(s.claim_next(w.owner))
        doc=s.run(i)
        assert doc['status']=='failed' and doc['write_nodes']==['tool'] and 'external write' in doc['error'] and len(calls)==1
        try:s.resume_run(i)
        except ValueError:pass
        else:raise AssertionError('resume allowed')
        print('after reclaim: failed, one send total, marker retained, resume blocked')
    else:assert s.claim_next('again')['id']==i
for kind in ['sqlite','postgres']:
 for mode in ['claim','write']:
    for fault in [False,True]:
        with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
            s=Store(url,Fernet.generate_key())
            try:asyncio.run(case(s,mode,fault))
            finally:s.engine.dispose()
