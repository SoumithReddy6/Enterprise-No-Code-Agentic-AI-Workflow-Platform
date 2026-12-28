"""A second read, a second read that raises, and a concurrent repair."""
from damage import *
from backend.tests.test_claim_rules import save_text
from sqlalchemy import event
for kind in ('sqlite','postgres'):
 for mode in ('late-finish','bad-query','repair-before','repair-after'):
    with setup(kind) as s:
        i=s.create_run(sample(),'test')['id']
        assert s.claim_next('A')['id']==i
        saved=stored(s,i)
        writer=Store(s.engine.url.render_as_string(hide_password=False),Fernet.generate_key())
        if mode.startswith('repair'):save_text(s,i,b'[]')
        else:save_text(s,i,b'3','accounting')
        reads=[]
        def inject(conn,cursor,sql,params,*_):
            if 'FROM runs' in sql:
                reads.append('page' if 'LIMIT' in sql else 'row')
                n=len(reads)
                if n==2 and mode=='bad-query':
                    return ('SELECT 1/0' if kind=='postgres' else 'SELECT * FROM missing_fixture'),{}
                if n==2 and mode=='late-finish':
                    assert writer.finish_run(i,'A','success',output='final')
                if mode.startswith('repair') and n==(2 if mode=='repair-before' else 3):
                    save_text(writer,i,saved)
                    assert writer.finish_run(i,'A','success',output='repaired')
            return sql,params
        event.listen(s.engine,'before_cursor_execute',inject,retval=True)
        try:
            row=s.runs()[0]
            print(kind,mode,reads,'list',row['status'],repr(row['output']),'damage',row['error']==DAMAGED_RUN)
        except Exception as e:
            if mode!='bad-query':raise
            print(kind,mode,reads,type(e).__name__,type(e.orig).__name__)
        finally:event.remove(s.engine,'before_cursor_execute',inject)
        writer.engine.dispose()
        if mode.startswith('repair'):print('fresh detail',s.run(i)['status'],s.run(i)['output'])
