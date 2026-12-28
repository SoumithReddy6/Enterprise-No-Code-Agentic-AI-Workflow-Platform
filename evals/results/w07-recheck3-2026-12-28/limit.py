"""Use five actual claims and releases. Never edit attempts. Check marker and other tenant."""
import os,sys,tempfile
from urllib.parse import urlparse
from pathlib import Path
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
tree=sys.argv[1]
sys.path.insert(0,str(Path(tree).resolve()))
from backend.app.storage import Store,RunRecord
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database
for kind in ('sqlite','postgres'):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        i=s.create_run(sample(),'first')['id']
        for _ in range(5):
            assert s.claim_next('worker')['id']==i
            s.release(i,'worker')
        j=s.create_run(sample(),'healthy',tenant_id='other')['id']
        with Session(s.engine) as t:
            row=t.get(RunRecord,i)
            row.data={**row.data,'truncated':True,'truncation_source':'a\ud800b' if kind=='sqlite' else 'a\0b','write_nodes':['send']}
            t.commit()
        def attempt():
            try:
                taken=s.claim_next('A')
                return ('first' if taken['id']==i else 'healthy') if taken else 'empty'
            except Exception as e:return type(e).__name__
        print(tree,kind,'after five releases',attempt(),attempt(),'healthy status',s.run(j,'other')['status'])
        if tree=='base':
            with Session(s.engine) as t:
                row=t.get(RunRecord,i)
                row.data={**row.data,'truncation_source':'confirmed'}
                t.commit()
            print('only source corrected',attempt(),'first',s.run(i)['status'],'marker',s.run(i)['write_nodes'])
        if tree=='head':
            assert s.run(j,'other')['status']=='running'
            print('exhausted status',s.run(i)['status'],'marker',s.run(i)['write_nodes'])
            try:s.resume_run(i)
            except ValueError:print('resume refused')
            else:raise AssertionError('resume accepted')
        s.engine.dispose()
