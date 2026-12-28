"""Run named mutants on their exact planned cases with unchanged controls at both ends."""
import sys,runpy,os,subprocess,json
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
items=sys.argv[1:]
root=Path.cwd()
e=Path(os.environ['E'])
sys.argv=['mutants.py',str(root/'head'),str(root/'all_variants'),sys.executable]
driver=runpy.run_path(str(e/'mutants/mutants.py'))
plan=driver['MUTANTS']
selected={k:v for k,v in plan.items() if k in items or not items}
for group in ['CLAIM','LEASE','SUPERVISION']:
    files=driver[group]
    targets=sorted(set(i for tests,_,_,_,ids in selected.values() if tests==files for i in ids))
    if not targets:continue
    for mid,(tests,_,_,_,ids) in plan.items():
        if tests!=files or (ids and mid not in selected):continue
        d=driver['prepare'](mid)
        want=ids or targets
        r=driver['pytest'](d,want,'--tb=line','--junitxml=out.xml')
        cases=driver['cases'](d/'out.xml')
        passed=set(want)==cases.keys() and r.returncode==int(bool(ids)) and all(s==('failed' if ids else 'passed') for s in cases.values())
        print(mid,'OK' if passed else 'INVALID','exit',r.returncode,'cases',len(cases),flush=True)
        if not passed: (root/(mid+'.log')).write_text(r.stdout+r.stderr)
        assert passed
