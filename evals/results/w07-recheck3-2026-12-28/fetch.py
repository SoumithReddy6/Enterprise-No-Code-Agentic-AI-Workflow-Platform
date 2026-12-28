"""Count actual psycopg FETCH operations. Tag primary and extra SELECTs separately."""
from damage import *
from sqlalchemy import event
from sqlalchemy.orm import Session
from backend.app.storage import RunRecord
from unittest.mock import patch
import psycopg
original=psycopg.ServerCursor._fetch_gen
def trace(self,num):
    got=yield from original(self,num)
    calls.append((num,len(got)))
    return got
with setup('postgres') as s,Session(s.engine) as session:
    for n in range(102):
        session.add(RunRecord(id=f'r{n:03}',tenant_id='local',created_at='t',status='success',name='x',data={'output':str(n)},accounting={}))
    session.commit()
    queries=[]
    def watch(conn,cursor,sql,*args):
        if 'FROM runs' in sql:queries.append('page' if 'LIMIT' in sql else 'extra')
    event.listen(s.engine,'before_cursor_execute',watch)
    with patch.object(psycopg.ServerCursor,'_fetch_gen',trace):
        for limit in (1,9,10,11,20,99,100):
            calls=[];queries.clear()
            result=s.runs_page(limit=limit)
            print(limit,'requested/received',calls,'selects',queries)
            assert sum(x[1] for x in calls)==limit+1 and max(x[0] for x in calls)==10
            assert len(result['items'])==limit and result['next_cursor']
            assert queries==['page']
        calls=[];queries.clear()
        last=s.runs_page(cursor=result['next_cursor'])
        print('tail',calls,'ids',[i['id'] for i in last['items']])
        assert not last['next_cursor'] and len({i['id'] for i in result['items']+last['items']})==102
    def fail(self,num):
        if len(calls)==2:
            return (yield from original(self,-100000000000000000000))
        return (yield from trace(self,num))
    calls=[]
    with patch.object(psycopg.ServerCursor,'_fetch_gen',fail):
        try:s.runs()
        except Exception as exc:print('third FETCH with invalid size after',calls,'propagated',type(exc).__name__,type(getattr(exc,'orig',None)).__name__)
        else:raise AssertionError('expected server error')
    assert len(s.runs())==100
