import os,sys,threading,time,tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from cryptography.fernet import Fernet
from sqlalchemy import text,event
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError
sys.path.insert(0,str(Path('head').resolve()))
from backend.tests.test_claim_rules import database,Store,job,sample,JobRecord,RunRecord,worker_dies
from backend.tests.test_auth import register,FastAPI,TestClient
from backend.app.auth import install_auth
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
os.environ['AUTH_REGISTRATION_MODE']='open'
for kind,strategy in [('sqlite','cas'),('postgres','cas'),('postgres','skip_locked')]:
 with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url,ThreadPoolExecutor(4) as pool:
    s=Store(url,Fernet.generate_key());s.claim_strategy=strategy
    create=lambda:s.create_run(sample(),'go')['id']
    print(kind,strategy,flush=True)
    i=create()
    def reject(conn,cursor,sql,*args):
        if sql.startswith('SELECT runs.'):raise OperationalError('read',{},RuntimeError())
    event.listen(s.engine,'before_cursor_execute',reject)
    try:s.claim_next('A')
    except OperationalError:pass
    else:raise AssertionError('missed injection')
    finally:event.remove(s.engine,'before_cursor_execute',reject)
    assert job(s,i)['status']=='queued' and job(s,i)['attempts']==0
    print('error after update, before commit: queued, attempts 0')
    real=s._document
    def block(*args):
        here.set();assert go.wait(6)
        return real(*args)
    here,go=threading.Event(),threading.Event()
    s._document=block
    a=pool.submit(s.claim_next,'A');assert here.wait(5)
    s._document=real
    assert s.request_cancel(i)=='running'
    go.set();assert a.result()['id']==i
    assert s.heartbeat(i,'A') is True
    s.finish_run(i,'A','success')
    assert job(s,i)['status']=='cancelled'
    print('postcommit concurrent cancel: heartbeat true, terminal cancelled')
    gate=threading.Barrier(3)
    def resume():
        gate.wait()
        try:return s.resume_run(i)['id']
        except ValueError:return None
    first,second=pool.submit(resume),pool.submit(resume)
    gate.wait()
    assert [first.result(),second.result()].count(i)==1
    assert s.claim_next('new')['id']==i and job(s,i)['attempts']==1
    s.finish_run(i,'new','success')
    print('two simultaneous resumes: one accepted, next attempt 1')
    # Delay materialization after commit, then let a second worker claim.
    i=create();here.clear();go.clear();s._document=block
    a=pool.submit(s.claim_next,'A',0.3);assert here.wait(5);s._document=real
    time.sleep(.45);b=s.claim_next('B')
    go.set();stale=a.result()
    print('delayed document returned same id to A and B',stale['id']==b['id'],'A finish',s.finish_run(i,'A','success'))
    assert s.finish_run(i,'B','success')
    # During first registration hold the worker job fence through its write to runs.
    i=create();assert s.claim_next('W')
    app=FastAPI();install_auth(app,s)
    with TestClient(app) as client,Session(s.engine) as session:
        assert s._fence(session,i,'W')
        waiting=threading.Event()
        def observed(conn,cursor,sql,*args):
            if sql.startswith('UPDATE execution_jobs'):waiting.set()
        event.listen(s.engine,'before_cursor_execute',observed)
        future=pool.submit(register,client)
        if kind=='postgres':assert waiting.wait(4) and not future.done()
        else:time.sleep(.35)
        session.execute(text('update runs set status=status where id=:i'),{'i':i})
        session.commit()
        response=future.result(timeout=10)
        assert response.status_code==201 and job(s,i)['tenant_id']==response.json()['tenant_id']==s.run_tenant(i,'W')
        print('registration and worker: 201, tenant matches')
    s.finish_run(i,'W','success')
    # Several full candidate pages with no runnable job.
    ids=[create() for _ in range(65)]
    with s.engine.begin() as c:
        c.execute(text("update execution_jobs set attempts=5 where status='queued'"))
    target=create()
    assert s.claim_next('next')['id']==target
    assert all(job(s,k)['status']=='failed' for k in ids)
    assert s.finish_run(target,'next','success')
    print('65 exhausted jobs closed, next healthy job returned by same call')
    # Non-object saved state. Check whether a healthy run behind it can progress.
    broken,healthy=create(),create()
    with Session(s.engine) as session:
        session.get(RunRecord,broken).data=['invalid']
        session.commit()
    errors=[]
    for _ in range(3):
        try:s.claim_next('T')
        except Exception as exc:errors.append(type(exc).__name__)
    print('invalid top-level state',errors,'attempts',job(s,broken)['attempts'],'healthy',job(s,healthy)['status'])
    s.engine.dispose()
