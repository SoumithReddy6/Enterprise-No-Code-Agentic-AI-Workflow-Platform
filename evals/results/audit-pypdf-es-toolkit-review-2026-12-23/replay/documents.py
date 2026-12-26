import os,sys,json,subprocess,hashlib
from pathlib import Path
root=Path.cwd()
e=root/'head/evals/results/audit-pypdf-es-toolkit-2026-12-23'
results=[]
for v in ['6.21.4','7.2.0','7.4.2']:
    env=dict(os.environ,PYTHONPATH=str(root/v))
    report=root/(v+'.extraction')
    summary = subprocess.check_output([sys.executable,str(e/'tools/extract_three.py'),str(root/'head'),str(report)],env=env,text=True)
    for line in summary.splitlines():
        key=line.rsplit(' ',2)[0]
        assert key in (e/'extraction.txt').read_text()
        print(key,'matches saved')
    obj=json.loads(report.read_text())
    assert obj['pypdf']==v
    results.append({k:r['pages'] for k,r in obj['files'].items()})
assert results[1]==results[2]
print('7.2.0 and 7.4.2 identical for the three submitted inputs')
for name,old in results[0].items():
    new=results[-1][name]
    assert len(old)==len(new)
    count=sum(x!=y for x,y in zip(old,new))
    diff=sum(''.join(x.split())!=''.join(y.split()) for x,y in zip(old,new))
    print(name,'changed',count,'of',len(old),'non-whitespace differences',diff)
    assert diff==0
