import json,os,subprocess,time
from pathlib import Path
s=Path.cwd()
python=s/'venv/bin/python'
driver=s/'head/evals/results/orjson-review-2026-12-20/mutants/mutants.py'
env=os.environ.copy()
for key in list(env):
    if key.startswith(('LANGSMITH_','LANGCHAIN_','RELAY_TEST_POSTGRES_URL','MILESTONE_POSTGRES_URL')):
        env.pop(key)
env.update(PYTHONDONTWRITEBYTECODE='1',DATA_DIR=str(s/'probe-data'),PYTHONHASHSEED='0')
runs=[
 ('previous-adverse-forwarding',s/'previous_wrapper_forwarding.py',1,['M00','M04']),
 ('extended-adverse',s/'extended_wrapper.py',1,['M00','M02','M04','M05','M06','M07','M08']),
 ('identity-substitution',s/'identity_wrapper.py',0,[])
]
for label,child,expected,invalid in runs:
    work=s/label;work.mkdir()
    t=time.monotonic()
    cmd=[str(python),str(driver),str(s/'head'),str(work),str(child),str(s/'old/backend/audit-exceptions.json')]
    with (s/f'{label}-output.txt').open('w') as f:
        p=subprocess.run(cmd,cwd=s,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=100)
        f.write(f'\ndriver exit {p.returncode} after {time.monotonic()-t:.1f}s\n')
    summary=json.loads((work/'summary.json').read_text())
    assert p.returncode==expected,(label,p.returncode)
    assert summary['invalid']==invalid,(label,summary['invalid'])
    assert summary['fatal']==[],(label,summary['fatal'])
    print(label,'exit',p.returncode, 'invalid',summary['invalid'],flush=True)
