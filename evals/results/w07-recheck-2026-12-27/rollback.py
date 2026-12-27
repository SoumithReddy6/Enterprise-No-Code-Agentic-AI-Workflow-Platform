"""Run the unmodified Bash block in the archive root. Separate processes for every Store."""
from pathlib import Path
from urllib.parse import urlparse
from cryptography.fernet import Fernet
import os,sys,subprocess,re,tempfile,shutil
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
sys.path.insert(0,str(Path('head').resolve()))
from backend.tests.test_parallel_accounting import database
from sqlalchemy import create_engine,text
from backend.app import schema
guide=Path('head/docs/operations.md').read_text()
cmd,=[b for b in re.findall(r'```bash\n(.*?)```',guide,re.S) if 'downgrade' in b]
def build(tree,code,want=0):
    r=subprocess.run([sys.executable,'-c',"""import os
from backend.app.storage import Store
from backend.tests.test_compiler import sample
from sqlalchemy import text
s=Store(os.environ['TEST_DB'],os.environ['TEST_KEY'])
"""+code],env=env,cwd=tree,capture_output=True,text=True,timeout=25)
    if want:assert 'SchemaStateError' in r.stderr and '0008_job_attempts' in r.stderr and r.returncode
    else:assert r.returncode==0,r.stderr[-220:]
    return r.stdout.strip()
for label in ['guide','connect']:
    target=Path('rollback-'+label)
    shutil.copytree('head',target)
    if label=='connect':
        p=target/'docs/operations.md';p.write_text(guide.replace('create_engine(url).begin()', 'create_engine(url).connect()'))
    for args in [['init','-q'],['add','-A'],['-c','user.name=test','-c','user.email=test@local','commit','-qm',label]]:
        subprocess.run(['git',*args],cwd=target,check=True)
    (target/'.venv').symlink_to(Path('venv').resolve(),target_is_directory=True)
    block,=[b for b in re.findall(r'```bash\n(.*?)```',(target/'docs/operations.md').read_text(),re.S) if 'downgrade' in b]
    assert (cmd==block)==(label=='guide')
    for kind in ['sqlite','postgres']:
        with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
            if kind=='sqlite':url=f'sqlite:///{tmp}/workflows.db'
            env=dict(os.environ,DATA_DIR=tmp,TEST_DB=url,TEST_KEY=Fernet.generate_key().decode())
            for v in ['DATABASE_URL','PYTHONPATH']:env.pop(v,None)
            if kind=='postgres':env['DATABASE_URL']=url
            build('head',"""a=s.create_run(sample(),'a')['id']; b=s.create_run(sample(),'b')['id']
assert s.claim_next('w')['id']==a
s.release(a,'w')""")
            build('old','',1)
            done=subprocess.run(['bash','-c',block],cwd=target,env=env,capture_output=True,text=True,timeout=30)
            assert done.returncode==0 and done.stdout.strip()=='schema revision: 0007_action_result_digest',done.stderr[-400:]
            eng=create_engine(url)
            with eng.connect() as c:assert schema.current_revision(c)=='0007_action_result_digest'
            eng.dispose()
            build('old',"""r=s.claim_next('old'); assert r['message']=='a';s.release(r['id'],'old')""")
            build('head',"""with s.engine.connect() as c:assert c.execute(text('select attempts,tenant_id from execution_jobs')).all()==[(0,'local')]*2""")
            print(label,kind,'old refused 0008,',done.stdout.strip(),'persisted, old claimed and released, new upgrade retained 2 jobs at 0')
