"""Real lock timeouts and approval transitions. No client credentials."""
from damage import *
from backend.tests.test_claim_rules import pause,worker_dies
from sqlalchemy import event
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError
from concurrent.futures import ThreadPoolExecutor
import threading
for kind in ['sqlite','postgres']:
 with setup(kind) as s:
    i=s.create_run(sample(),'ok')['id']
    s.claim_strategy='cas'
    def timeout(dbapi,*_):
        if kind=='sqlite':dbapi.execute('pragma busy_timeout=140')
        else:
            dbapi.execute("set lock_timeout='170ms'")
            dbapi.commit()
    event.listen(s.engine,'checkout',timeout)
    with s.engine.connect() as locker:
        if kind=='sqlite':locker.exec_driver_sql('BEGIN IMMEDIATE')
        else:locker.exec_driver_sql('lock table runs in access exclusive mode')
        for op,fn in [('claim',lambda:s.claim_next('A')),('cancel',lambda:s.request_cancel(i)),('resume',lambda:s.resume_run(i))]:
            try:fn()
            except OperationalError as exc:print(kind,op,'propagated',type(exc.orig).__name__,str(exc.orig).splitlines()[0][:68])
            else:raise AssertionError('lock failure hidden')
        locker.rollback()
    assert job(s,i)['attempts']==0 and job(s,i)['status']=='queued' and s.run(i)['status']=='queued'
    event.remove(s.engine,'checkout',timeout)
    print(kind,'healthy untouched after lock errors')
    assert s.claim_next('w')['id']==i and s.finish_run(i,'w','success')
    if kind=='sqlite':
        i=s.create_run(sample(),'test')['id']
        spoil(s,i,'utf8',sqlite['utf8'])
        offered=[]
        def error_once(conn,cursor,sql,*etc):
            if not offered and 'runs.data AS runs_data' in sql:
                offered.append(1)
                raise OperationalError(sql,{},Exception('injected unrelated lost connection'))
        event.listen(s.engine,'before_cursor_execute',error_once)
        try:answer=call(lambda:s.claim_next('owner'))
        finally:event.remove(s.engine,'before_cursor_execute',error_once)
        print('SQLite unrelated OperationalError with already invalid data: injected',len(offered),'answer',answer,'job',job(s,i)['status'],'attempts',job(s,i)['attempts'])
 with setup(kind) as s:
    i,a=waits_for_approval(s);spoil(s,i,'array',b'[]')
    wrong=[call(f) for f in [lambda:s.request_cancel(i,'other'),lambda:s.resume_run(i,'other'),lambda:s.run(i,'other'),lambda:approvals.decide(s,i,'other',a['id'],a['digest'],'approve'),lambda:approvals.decide(s,i,'other',a['id'],a['digest'],'reject')]]
    assert wrong==['KeyError']*5 and s.runs('other')==[] and approval_status(s,a)=='pending'
    print(kind,'foreign tenant hidden, five refusals, status unchanged')
    with s.engine.begin() as c:c.execute(text('update run_approvals set expires_at=0'))
    with ThreadPoolExecutor(4) as pool, Session(s.engine) as holder:
        holder.execute(text('update execution_jobs set owner=owner where run_id=:i'),dict(i=i))
        waiting=[threading.Event() for _ in range(4)]
        who=threading.local()
        def watch(conn,cur,sql,*_):
            if hasattr(who,'slot') and sql.startswith('UPDATE execution_jobs'):waiting[who.slot].set()
        event.listen(s.engine,'before_cursor_execute',watch)
        def run(n,fn):
            who.slot=n
            return call(fn)
        actions=[lambda:s.request_cancel(i),lambda:s.resume_run(i),lambda:approvals.expire_pending(s),lambda:approvals.decide(s,i,'local',a['id'],a['digest'],'reject')]
        results=[pool.submit(run,n,f) for n,f in enumerate(actions)]
        assert all(e.wait(3) for e in waiting[:3])
        if kind=='postgres':assert waiting[3].wait(2)
        holder.execute(text('update runs set status=status where id=:i'),dict(i=i))
        holder.commit()
        answers=[f.result(timeout=5) for f in results]
        event.remove(s.engine,'before_cursor_execute',watch)
        assert job(s,i)['status']=='cancelled' and stored(s,i)==b'[]'
        print(kind,'cancel/resume/sweep/reject concurrent:',answers,'approval',approval_status(s,a),'terminal events',len([r for r in s.run_events(i) if r.get('reason')=='unreadable']))
