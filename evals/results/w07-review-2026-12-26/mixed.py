"""Run from scratch root. One process holds an open parent Store across schema upgrade."""
import os,sys,subprocess,tempfile
from pathlib import Path
from urllib.parse import urlparse
from cryptography.fernet import Fernet
from sqlalchemy import text,inspect
from alembic import command
sys.path.insert(0,str(Path('head').resolve()))
from backend.app import schema
from backend.app.storage import Store
from backend.tests.test_claim_rules import job,database,sample,killed,pause
from backend.tests.test_worker_supervision import ECHO
oldcode="""
import sys,os
from backend.app.storage import Store
from backend.app import approvals
from backend.tests.test_compiler import sample
s=Store(os.environ['DB'],os.environ['KEY'])
id=s.create_run(sample(),'original',tenant_id='one')['id']
print(id,flush=True)
for line in sys.stdin:
    op,_,id=line.strip().partition(' ')
    if op=='queue': out=s.create_run(sample(),'old',tenant_id='one')['id']
    if op=='resume': out=s.resume_run(id)['status']
    if op=='approve':
        a=s.run(id)['approvals'][0]
        out=approvals.decide(s,id,'local',a['id'],a['digest'],'approve')['status']
    if op=='claim': out=s.claim_next('old')['id']
    if op=='startup':
        try: Store(os.environ['DB'],os.environ['KEY']); out='opened'
        except Exception as exc: out=type(exc).__name__+' '+str(exc)[:95]
    print(out,flush=True)
"""
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
for kind in ['sqlite','postgres']:
 with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
    key=Fernet.generate_key()
    with subprocess.Popen([sys.executable,'-c',oldcode],cwd='base',env=dict(os.environ,DB=url,KEY=key.decode()),stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        def ask(q):
            proc.stdin.write(q+'\n');proc.stdin.flush()
            result=proc.stdout.readline().strip()
            assert result
            return result
        first=proc.stdout.readline().strip()
        s=Store(url,key)
        assert job(s,first)['tenant_id']=='one'
        assert ask('claim')==first
        print(kind,'old worker claim attempts',job(s,first)['attempts'],'old startup',ask('startup'))
        assert s.finish_run(first,'old','success')
        new=ask('queue')
        print('old enqueue',job(s,new)['tenant_id'],job(s,new)['attempts'])
        assert s.claim_next('B')['id']==new
        s.finish_run(new,'B','success')
        for action in ['resume','approve']:
            i=s.create_run(sample(),action)['id']
            killed(s,i,4)
            assert s.claim_next('fifth')['id']==i
            if action=='resume': s.finish_run(i,'fifth','failed',error='ordinary failure')
            else: pause(s,i,'fifth')
            outcome=ask(action+' '+i)
            count=job(s,i)['attempts']
            next_run=s.claim_next('new')
            print(kind,action,'old API',outcome,'attempts after decision',count,'new claim returned',bool(next_run),'state',job(s,i)['status'],'error',s.run(i)['error'])
            if not next_run and action=='resume':
                s.resume_run(i)
                assert s.claim_next('fresh')['id']==i and job(s,i)['attempts']==1
                s.finish_run(i,'fresh','success')
                print('new resume control: first claim succeeds')
        proc.stdin.close()
        with s.engine.begin() as c:
            def rows():return c.execute(text('select run_id,status,owner,lease_until,cancel_requested,created from execution_jobs order by run_id')).all()
            before=rows()
            command.downgrade(schema._config(c),'0007_action_result_digest')
            assert rows()==before and 'scheduler_tenants' not in inspect(c).get_table_names()
            schema.upgrade(c,'0008_job_attempts')
            assert rows()==before and c.scalar(text('select count(*) from execution_jobs where attempts!=0 or tenant_id is null'))==0
            print(kind,'downgrade/re-upgrade preserved',len(before),'legacy job rows; counters reset')
        s.engine.dispose()
