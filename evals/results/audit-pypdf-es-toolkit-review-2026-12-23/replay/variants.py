"""Use the submitted driver. Commit each package mutation before its tests, in a throwaway repository."""
from pathlib import Path
import subprocess,sys,os,json,shutil
root=Path.cwd()
e=root/'head/evals/results/audit-pypdf-es-toolkit-2026-12-23'
text=(e/'tools/mutants.py').read_text()
needle='    env = {**os.environ'
assert text.count(needle)==1
text=text.replace(needle,'''    for args in (['init','-q'],['add','-A'],['-c','user.name=probe','-c','user.email=probe@local','commit','-qm',name]):
        subprocess.run(['git',*args],cwd=target,check=True)
'''+needle)
run=subprocess.run([sys.executable,'-c',text,str(root/'head'),str(root/'7.4.2'),str(root/'mutants')],capture_output=True,text=True,timeout=160)
assert run.returncode==0,run.stderr+run.stdout
parsed=json.loads(run.stdout)
assert parsed.keys()=={'M00','M01','M02','M03','M04','M05'}
saved=json.loads((e/'mutants.json').read_text())
for key,r in parsed.items():
    assert r['cases run']==5 and r['failed']==r['planned']==saved[key]['planned']
    print(key,r['result'],r['failed'],r['reason'],'exact match',r==saved[key])
