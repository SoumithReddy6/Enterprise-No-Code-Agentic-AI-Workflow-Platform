"""Select exact planned cases, with controls on their union for each group."""
import sys,runpy,os
from pathlib import Path
from urllib.parse import urlparse
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
root=Path.cwd()
e=Path(os.environ['E'])
items=sys.argv[1:]
sys.argv=['mutants.py',str(root/'head'),str(root/('focused' if items else 'full')),sys.executable]
driver=runpy.run_path(str(e/'mutants/mutants.py'))['w07']
plan=driver.MUTANTS
assert set(items)<=plan.keys()
selected={k:v for k,v in plan.items() if k in items or not items}
for group in dict.fromkeys((k[0],v[0]) for k,v in selected.items()):
    targets=sorted(set(i for k,(files,_,_,_,ids) in selected.items() if group==(k[0],files) for i in ids))
    if not targets:continue
    for mid,(tests,_,_,_,ids) in plan.items():
        if group!=(mid[0],tests) or (ids and mid not in selected):continue
        d=driver.prepare(mid)
        want=ids or targets
        r=driver.pytest(d,want,'--tb=line','--junitxml=out.xml')
        cases=driver.cases(d/'out.xml')
        passed=set(want)==cases.keys() and r.returncode==int(bool(ids)) and all(s==('failed' if ids else 'passed') for s in cases.values())
        print(mid,'OK' if passed else 'INVALID','exit',r.returncode,'cases',len(cases),flush=True)
        if not passed:(root/(mid+'.log')).write_text(r.stdout+r.stderr)
        assert passed
