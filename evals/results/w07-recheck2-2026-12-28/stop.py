"""Stop three runs together. Signal this probe process only. All write calls are stubs."""
from damage import *
import signal,asyncio,threading,logging
from backend.app.worker import Worker,serve_until_stopped
from backend.tests.test_platform_integration import write_flow
from sqlalchemy.exc import OperationalError
lines=[]
class Log(logging.Handler):
    def emit(self,r):lines.append(json.loads(r.getMessage()))
logger=logging.getLogger('relay.journal')
logger.setLevel(logging.INFO);logger.addHandler(Log())
async def probe(s,kind,mode):
    w=Worker(s,concurrency=3)
    ids=[]
    conn=w.tools.save_connection(dict(name='Test',provider='http',endpoint='https://example.com'))
    for _ in range(3):ids.append(s.create_run(write_flow(conn['id']).model_dump(),'{}')['id'])
    calls=[]
    waiting=threading.Event();go=threading.Event()
    async def send(*args,**kw):
        calls.append(1)
        try:await asyncio.Event().wait()
        finally:
            if mode=='cleanup-error':raise RuntimeError('probe cleanup error')
    w.tools.execute=send
    orig=s.claim_next
    def hold(*args):
        j=orig(*args)
        if j and j['id']==ids[-1]:
            waiting.set()
            assert go.wait(10)
            if mode=='claim-error':raise OperationalError('claim',{},Exception('probe'))
        return j
    s.claim_next=hold
    attempts=[]
    def fail(i,owner):
        attempts.append(i)
        raise OperationalError('release',{},Exception('probe'))
    s.release=fail
    task=asyncio.create_task(serve_until_stopped(w))
    assert await asyncio.to_thread(waiting.wait,8)
    for _ in range(200):
        if len(calls)==2:break
        await asyncio.sleep(.01)
    assert len(calls)==2
    lines.clear()
    for sig in [signal.SIGTERM,signal.SIGINT]:
        os.kill(os.getpid(),sig);await asyncio.sleep(.05)
    go.set()
    await asyncio.wait_for(task,5)
    failures=[r for r in lines if r['event']=='run.release_failure']
    expect=ids[:2] if mode=='claim-error' else ids
    assert sorted(expect)==sorted(attempts)==sorted(r['run_id'] for r in failures)
    assert all(r['error_type']=='OperationalError' for r in failures)
    assert not any(r.get('status')=='released' for r in lines)
    assert all(job(s,i)['status']=='running' for i in ids)
    assert len([r for r in lines if r['event']=='worker.poll_failure'])==int(mode=='claim-error')
    print(kind,mode,'shutdown finished, failures matched by ID',len(failures),'other events',[(r['event'],r.get('error_type')) for r in lines if r not in failures])
    assert orig('early') is None
    for i in ids[:2]:
        assert s.run(i)['write_nodes']==['tool']
        with s.engine.begin() as c:c.execute(text('update execution_jobs set lease_until=0 where run_id=:i'),dict(i=i))
        await asyncio.wait_for(w.execute(orig(w.owner)),3)
        assert s.run(i)['status']=='failed' and call(lambda:s.resume_run(i))=='ValueError' and len(calls)==2
    print('2 interrupted sends, 2 markers, no replay, both resumes refused')
for kind in ['sqlite','postgres']:
 for mode in ['release','claim-error','cleanup-error']:
    with setup(kind) as s:asyncio.run(probe(s,kind,mode))
