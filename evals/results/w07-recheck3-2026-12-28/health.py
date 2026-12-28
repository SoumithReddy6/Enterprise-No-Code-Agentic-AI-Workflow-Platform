"""Compare complete healthy route answers on the same database and ids across builds."""
import os,sys,subprocess
from damage import *
from backend.tests.test_worker_supervision import ECHO
child="""
import os,json
from fastapi.testclient import TestClient
from backend.app.main import create_app
from sqlalchemy import text
app=create_app(os.environ['DB'],os.environ['KEY'].encode(),auth_enabled=False,embedded_worker=False)
with TestClient(app) as c:
 ids=os.environ['IDS'].split()
 def read(path):
    r=c.get(path)
    assert r.status_code==200
    return r.json()
 page=read('/api/runs/page?limit=2')
 answer=[read('/api/runs'),page,read('/api/runs/page?limit=2&cursor='+page['next_cursor'])]+[read('/api/runs/'+i) for i in ids]
 if os.environ['WRITE']=='yes':
    for i in ids[:3]:
        for op in ('cancel','resume'):
            r=c.post('/api/runs/'+i+'/'+op)
            answer.append([r.status_code,r.json()])
 print(json.dumps(answer,sort_keys=True))
"""
for kind in ('sqlite','postgres'):
 with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
    key=Fernet.generate_key()
    s=Store(url,key)
    ids=[]
    for state in ('failed','cancelled','success','running','queued'):
        i=s.create_run(ECHO,state)['id']; ids.append(i)
        if state!='queued':
            assert s.claim_next('w')['id']==i
            if state!='running':assert s.finish_run(i,'w',state)
    def read(tree):
        r=subprocess.run([sys.executable,'-c',child],cwd=tree,capture_output=True,text=True,env=dict(os.environ,DB=url,KEY=key.decode(),IDS=' '.join(ids),WRITE='yes'),timeout=25)
        assert r.returncode==0,r.stderr[-200:]
        return json.loads(r.stdout)
    with s.engine.connect() as c:
        rows={table:c.execute(text('select * from '+table)).mappings().all() for table in ('runs','execution_jobs','run_events')}
    from backend.app.storage import Base
    before=read('base')
    with s.engine.begin() as c:
        for table,contents in rows.items():
            t=Base.metadata.tables[table]
            c.execute(t.delete())
            for d in contents:
                vals={k:(json.loads(v) if isinstance(v,str) and t.c[k].type.__class__.__name__=='JSON' else v) for k,v in d.items()}
                c.execute(t.insert().values(**vals))
    after=read('head')
    print(kind,'full list, two pages, five details and six POST answers equal',before==after,'different indices',[j for j,(x,y) in enumerate(zip(before,after)) if x!=y])
    print('HTTP',[(v[0],v[1].get('status','refused')) for v in after[-6:]])
    print('store cancel running and queued:',*[s.request_cancel(i) for i in ids[-2:]])
    s.engine.dispose()
