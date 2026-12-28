"""Independent failure injection and boundary controls. Every connection uses a disposable DB."""
from damage import *
import re,subprocess
from sqlalchemy import event,create_engine,inspect
from backend.app import schema
# Fail in the transaction commit callback before any success print in the actual command.
hook=Path('hook')
hook.mkdir(exist_ok=True)
(hook/'sitecustomize.py').write_text("""from sqlalchemy import event
from sqlalchemy.engine import Engine
@event.listens_for(Engine,'commit')
def refuse(connection):
    connection.exec_driver_sql('select * from no_such_table_for_probe')
""")
cmd,=[b for b in re.findall(r'```bash\n(.*?)```',Path('head/docs/operations.md').read_text(),re.S) if 'downgrade' in b]
for kind in ('sqlite','postgres'):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        store=Store(url,Fernet.generate_key())
        store.create_run(sample(),'test')
        store.engine.dispose()
        proc=subprocess.run(['bash','-c',cmd],cwd='rollback-guide',env=dict(os.environ,DATA_DIR=tmp,DATABASE_URL=url,PYTHONPATH=str(hook.resolve())),text=True,capture_output=True,timeout=15)
        assert proc.returncode and 'no_such_table_for_probe' in proc.stderr
        with store.engine.connect() as c:
            print('before-commit fault',kind,'exit',proc.returncode,'stdout',proc.stdout.strip(),'fresh revision',schema.current_revision(c),'scheduler',inspect(c).has_table('scheduler_tenants'))
        store.engine.dispose()
# SQLite itself interrupts the statement on a healthy run, then on one with proven damage.
for damaged in [False,True]:
    with setup('sqlite') as s:
        i=s.create_run(sample(),'ok')['id']
        if damaged:spoil(s,i,'utf8',sqlite['utf8'])
        seen=[]
        def interrupt(conn,cursor,sql,*args):
            if 'runs.data AS runs_data' in sql and not seen:
                def handler():
                    seen.append(1)
                    cursor.connection.set_progress_handler(None,0)
                    return 1
                cursor.connection.set_progress_handler(handler,1)
        event.listen(s.engine,'before_cursor_execute',interrupt)
        try:result=s.claim_next('new')
        except Exception as exc:result=type(exc).__name__+' '+str(exc.orig)
        event.remove(s.engine,'before_cursor_execute',interrupt)
        print('SQLite interrupted read, invalid data',damaged,'interrupts',len(seen),'outcome',str(result)[:45],'job',job(s,i)['status'],'attempts',job(s,i)['attempts'])
# Malformed JSON accepted as object by one parser only.
with setup('sqlite') as s:
    i=s.create_run(sample(),'test')['id']
    before=stored(s,i)
    raw=before[:-1]+b', "invalid": NaN}'
    spoil(s,i,'nan',raw)
    with s.engine.connect() as c:print('SQLite json_valid for NaN',c.scalar(text('select json_valid(data) from runs')))
    result=call(lambda:s.claim_next('A'))
    print('NaN member returned for execution',isinstance(result,dict),'job',job(s,i)['status'],'document unchanged',stored(s,i)==raw)
with setup('postgres') as s:
    i=s.create_run(sample(),'test')['id']
    s.create_run(sample(),'healthy')
    spoil(s,i,'escaped-null',common['escaped-null'])
    try:print('escaped NUL scalar list rows',len(s.runs()))
    except Exception as exc:print('PostgreSQL scalar list',type(exc.orig).__name__,str(exc.orig).splitlines()[0][:100])
