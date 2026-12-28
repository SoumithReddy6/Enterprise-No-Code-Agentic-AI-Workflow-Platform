"""Probe what is validated, before or after operator metric normalization."""
import sys,json,tempfile,os
from pathlib import Path
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from backend.app.storage import Store,RunRecord
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
for kind in ['sqlite','postgres']:
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        for tr,source in [(True,v) for v in ('confirmed','legacy_checkpoint_unverified','confirmed ','Confirmed','',0,False,[],{},None,'\0','\ud800','a'*42,['x'])]+[(False,'bad'),(False,'')]:
            i=s.create_run(sample(),'first')['id']
            with Session(s.engine) as t:
                r=t.get(RunRecord,i)
                r.data={**r.data,'truncated':tr,'truncation_source':source,'write_nodes':['tool']}
                t.commit()
            try:status=s.request_cancel(i)
            except Exception as e:status=type(e).__name__
            with Session(s.engine) as t:
                r=t.get(RunRecord,i)
                print(kind,tr,ascii(source),status,'copied duration',r.duration_seconds is not None,'column source',ascii(r.truncation_source),'marker',r.data['write_nodes'])
        s.engine.dispose()
