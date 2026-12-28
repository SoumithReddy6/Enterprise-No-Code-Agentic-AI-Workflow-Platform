"""Run with head and variants/T09. Distinguish SQL NULL, JSON null, and a concurrent finish."""
import sys,os,tempfile
from pathlib import Path
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree=sys.argv[1]
sys.path.insert(0,str(Path(tree).resolve()))
from cryptography.fernet import Fernet
from sqlalchemy import text,event
from backend.app.storage import Store
from backend.tests.test_claim_rules import sample,save_text
from backend.tests.test_parallel_accounting import database
for kind in ('sqlite','postgres'):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        ids=[s.create_run(sample(),'first')['id'] for _ in range(4)]
        i=ids[0]
        assert s.claim_next('A')['id']==i
        for k in ids[:2]:save_text(s,k,b'null','accounting')
        with s.engine.begin() as c:c.execute(text('update runs set accounting=NULL where id=:i'),{'i':ids[2]})
        def watch(conn,cursor,sql,*args):
            if 'FROM runs' not in sql:return
            if 'LIMIT' in sql:
                if mode=='finish' and not seen:
                    seen.append(True)
                    assert s.finish_run(i,'A','success',output='final')
            elif mode=='fault':
                conn.exec_driver_sql('SELECT 1/0' if kind=='postgres' else 'select * from missing_fixture')
            elif not seen:extra.append(1)
        event.listen(s.engine,'after_cursor_execute',watch)
        for mode in ('stable','fault','finish'):
            if kind=='sqlite' and mode=='finish':continue  # SQLite serializes a writer behind a live read.
            seen=[];extra=[]
            try:rows=s.runs()
            except Exception as e:
                if mode!='fault':raise
                print(tree,kind,mode,type(e).__name__)
                continue
            a=next(r for r in rows if r['id']==i)
            print(tree,kind,mode,len(rows),'rows',len(extra) if mode=='stable' else '-', 'extra SELECTs',a['status'],repr(a['output']),bool(a['finished_at']))
            assert (a['status'],a['output'],bool(a['finished_at'])) in [('running','',False),('success','final',True)]
        s.engine.dispose()
