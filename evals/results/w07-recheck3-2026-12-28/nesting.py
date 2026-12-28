"""Check Python's per-call recursion boundary using existing JSON in isolated fixtures."""
import os,sys,tempfile,json
from urllib.parse import urlparse
from pathlib import Path
from cryptography.fernet import Fernet
from sqlalchemy import text
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree=sys.argv[1]
sys.path.insert(0,str(Path(tree).resolve()))
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database
from backend.app.storage import Store
from fastapi.testclient import TestClient
from backend.app.main import create_app
for kind in ('sqlite','postgres'):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        key=Fernet.generate_key()
        s=Store(url,key)
        i=s.create_run(sample(),'test')['id']
        with s.engine.connect() as c:base=c.scalar(text('select cast(data as text) from runs'))
        normal=json.loads(base)
        normal['output']='saved'
        with TestClient(create_app(url,key,embedded_worker=False,auth_enabled=False),raise_server_exceptions=False) as client:
            seen={}
            for depth in range(880,1011,2):
                raw=json.dumps(normal)[:-1]+',"extra":'+'['*depth+'1'+']'*depth+'}'
                with s.engine.begin() as c:
                    col='json' if kind=='postgres' else 'text'
                    c.execute(text('update runs set data=cast(:v as '+col+')'),dict(v=raw))
                def answer(path):
                    r=client.get('/api/runs'+path)
                    if r.status_code!=200:return r.status_code
                    if b'The saved state of this run could not be read.' in r.content:return 'reason'
                    if b'"output":"saved"' in r.content:return 'saved'
                    return 'other'
                pair=answer(''),answer('/'+i)
                seen.setdefault(pair,[]).append(depth)
            print(tree,kind,[(min(ds),max(ds),p) for p,ds in seen.items()])
        s.engine.dispose()
