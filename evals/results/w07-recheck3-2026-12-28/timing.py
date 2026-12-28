"""Two 100-run fixtures with identical JSON byte sizes, different escaping."""
import os,sys,tempfile,time,json,statistics
from pathlib import Path
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree,shape=sys.argv[1:]
sys.path.insert(0,str(Path(tree).resolve()))
from backend.tests.test_parallel_accounting import database
from backend.app.storage import Store,RunRecord
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
with tempfile.TemporaryDirectory() as tmp,database('postgres',Path(tmp)) as url:
    s=Store(url,Fernet.generate_key())
    with Session(s.engine) as t:
        sizes=[]
        for i in range(100):
            def part(j):
                text=f'{i} {j} some words of a "document"\n'*30
                return text if shape=='quoted' else 'p'*(len(json.dumps(text))-2)
            data={'output':f'out {i}','error':'','finished_at':'t','checkpoints':{f'n{j}':{'text':part(j),'n':j} for j in range(850)}}
            sizes.append(len(json.dumps(data)))
            t.add(RunRecord(id=f'r{i:04}',tenant_id='local',created_at='t',status='success',name='x',data=data))
        t.commit()
    times=[]
    for _ in range(8):
        start=time.perf_counter()
        assert len(s.runs_page()['items'])==100
        times.append(round((time.perf_counter()-start)*1000,1))
    print(tree,shape,'min/max bytes',min(sizes),max(sizes),'7 reads ms',times[1:],'median',statistics.median(times[1:]))
    s.engine.dispose()
