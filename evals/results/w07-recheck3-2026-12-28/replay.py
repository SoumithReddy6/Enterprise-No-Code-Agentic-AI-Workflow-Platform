"""Select exact planned cases, with controls on their union for each group."""
import sys,runpy,os
from pathlib import Path
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
root=Path.cwd()
e=Path(os.environ['E'])
sys.argv=['mutants.py',str(root/'head'),str(root/'variants'),sys.executable]
module=runpy.run_path(str(e/'mutants/mutants.py'))
driver=module['w07']
plan=driver.MUTANTS
chosen=module['RUN']+['T09']
assert len(set(chosen))==42
for mid in chosen:
    tests,path,old,new,ids=plan[mid]
    assert bool(ids)==bool(path)
    want=ids or sorted({i for other in chosen if tests==plan[other][0] for i in plan[other][-1]})
    d=driver.prepare(mid)
    assert want and len(set(want))==len(want)
    r=driver.pytest(d,want,'--tb=line','--junitxml=out.xml')
    cases=driver.cases(d/'out.xml')
    kill=bool(ids) and mid!='T09'
    ok=set(want)==cases.keys() and r.returncode==int(kill) and all(s==('failed' if kill else 'passed') for s in cases.values())
    print(mid,('killed' if kill else 'survived' if ids else 'control') if ok else 'INVALID','exit',r.returncode,'cases',len(cases),flush=True)
    if not ok:(root/(mid+'.log')).write_text(r.stdout+r.stderr)
