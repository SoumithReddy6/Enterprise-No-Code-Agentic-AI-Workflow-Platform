"""Repeat failure boundaries in parent code to separate inherited behavior from regressions."""
import os,sys,subprocess
from pathlib import Path
for path in ['damage','sweep','stale']:
    t=Path('out/'+path+'.py').read_text()
    if path=='damage':
        t=t.replace("Path('head')","Path('base')").replace('from backend.app.storage import DAMAGED_RUN',"DAMAGED_RUN='none'").replace('database,Store,job,stored,sample,api,waits_for_approval,approvals,approval_status', 'database,Store,job,sample,approvals,worker_dies,pause').replace("common={", """from sqlalchemy import text
def waits_for_approval(s):
    i=s.create_run(sample(),'approval')['id']
    assert s.claim_next('A')['id']==i
    return i,pause(s,i,'A')
def approval_status(s,a):
    with s.engine.connect() as c:return c.scalar(text('select status from run_approvals where id=:i'),{'i':a['id']})
common={""")
        Path('ancestor.py').write_text(t)
    else:
        prog=t.replace('from damage import *','from ancestor import *').replace('from backend.tests.test_worker_supervision import ECHO','from backend.tests.test_worker_supervision import ECHO')
        subprocess.run([sys.executable,'-c',prog],check=True,timeout=40)
