"""Finish a healthy run during a history request. Create both rows through the API."""
from damage import *
from backend.tests.test_worker_supervision import ECHO
from sqlalchemy import event
for path in ('/api/runs','/api/runs/page'):
    for message in ('ordinary','a\0b'):
        with setup('postgres') as s,api(s) as c:
            def start(m):
                r=c.post('/api/runs',json={'workflow':ECHO,'message':m})
                assert r.status_code==201,r.status_code
                return r.json()['id']
            i=start('hello')
            assert s.claim_next('worker')['id']==i
            j=start(message)
            seen=[]
            def finish(conn,cursor,sql,*args):
                if not seen and sql.startswith('SELECT') and 'FROM runs' in sql and 'LIMIT' in sql:
                    seen.append('projection' if 'json_typeof' in sql else 'fallback')
                    assert s.finish_run(i,'worker','success',output='final')
            engine=c.app.state.store.engine
            event.listen(engine,'after_cursor_execute',finish)
            r=c.get(path)
            event.remove(engine,'after_cursor_execute',finish)
            assert r.status_code==200 and seen
            item=next(x for x in (r.json()['items'] if path.endswith('/page') else r.json()) if x['id']==i)
            detail=c.get('/api/runs/'+i).json()
            print(path,'201 twice, sibling NUL',message!='ordinary','commit after',seen,'HTTP',r.status_code,'row',item['status'],repr(item['output']),'finished',bool(item['finished_at']),'detail',detail['status'])
