"""Do two sessions observe a coherent row when a worker finishes during the history request?"""
from damage import *
from sqlalchemy import event
for unusual in (False,True):
    with setup('postgres') as s:
        i=s.create_run(sample(),'normal')['id']
        assert s.claim_next('worker')['id']==i
        s.create_run(sample(),'a\0b' if unusual else 'ordinary')
        seen=[]
        def end(conn,cursor,sql,*args):
            if not seen and sql.startswith('SELECT') and 'FROM runs' in sql and 'LIMIT' in sql:
                seen.append('projection' if 'json_typeof' in sql else 'fallback')
                assert s.finish_run(i,'worker','success',output='final')
        event.listen(s.engine,'after_cursor_execute',end)
        item=next(r for r in s.runs() if r['id']==i)
        event.remove(s.engine,'after_cursor_execute',end)
        print('other message contains NUL',unusual,'commit after',seen,'healthy listed row',item['status'],repr(item['output']),'finished',bool(item['finished_at']),'actual status',s.run(i)['status'])
