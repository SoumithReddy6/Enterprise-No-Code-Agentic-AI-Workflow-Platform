from pathlib import Path
from xml.etree import ElementTree as ET
import re,json
fix=Path('head/evals/results/w06-2026-12-21/recheck-fix')
def cases(path):
    rows={}
    for c in ET.parse(path).iter('testcase'):
        k=c.get('classname').replace('.','/')+'.py::'+c.get('name')
        assert k not in rows and c.find('skipped') is None and c.find('error') is None
        f=c.find('failure')
        rows[k]=f.get('message').splitlines()[0][:145] if f is not None else None
    return rows
red=cases('base.xml')
green=cases('head.xml')
assert len(red)==15 and set(red)==set(green) and not any(green.values())
expected=dict(re.findall(r'^(backend/\S+) (PASSED|FAILED)',(fix/'red-74e0177.txt').read_text(),re.M))
assert expected=={k:'FAILED' if v else 'PASSED' for k,v in red.items()}
print('all parent cases and outcomes match. All 15 passed on HEAD')
for k,v in red.items(): print(k,v or 'passed')
m=cases('mut/M00/junit.xml')
assert len(m)==35 and not any(m.values())
saved=json.loads((fix/'mutants.json').read_text())
fresh=json.loads(Path('mut/summary.json').read_text())
assert not fresh['invalid']
for mid,r in fresh['rows'].items():
    cases_run=cases(f'mut/{mid}/junit.xml')
    assert r==saved['rows'][mid] and set(m)==set(cases_run)
    assert {k for k,v in cases_run.items() if v}==set(r['planned'])
    print(mid,'matches saved row,',len(m),'cases, exit',r['exit'])
    for k in r['planned']: print('planned',k,cases_run[k])
