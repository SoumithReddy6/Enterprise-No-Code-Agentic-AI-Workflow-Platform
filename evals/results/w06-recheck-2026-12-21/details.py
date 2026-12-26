"""Compare our fresh JUnit reports to the submitted outcomes."""
from xml.etree import ElementTree as ET
from pathlib import Path
import json,re
fix=Path('head/evals/results/w06-2026-12-21/review-fix')
def cases(file):
    rows={}
    for c in ET.parse(file).iter('testcase'):
        case=c.get('classname').replace('.','/')+'.py::'+c.get('name')
        assert case not in rows and c.find('skipped') is None and c.find('error') is None
        failure=c.find('failure')
        rows[case]=None if failure is None else failure.get('message').splitlines()[0][:105]
    return rows
reds=set()
for side in ['old','base','head']:
    result=cases(side+'.xml')
    print(side,len(result),'cases')
    for k,v in result.items():
        print(k, v or 'passed')
        if v: reds.add(k)
assert reds==set(re.findall(r'^FAILED (backend/\S+)',(fix/'red-b8dabe2.txt').read_text(),re.M))
print('all four red IDs match')
assert cases('base.xml').keys()==cases('head.xml').keys()
submitted=json.loads((fix/'mutants.json').read_text())
fresh=json.loads(Path('mut/summary.json').read_text())
assert not fresh['invalid']
expected=cases('mut/M00/junit.xml')
assert len(expected)==31 and not any(expected.values())
for mid,row in fresh['rows'].items():
    result=cases(f'mut/{mid}/junit.xml')
    assert set(result)==set(expected)
    assert row==submitted['rows'][mid]
    print(mid,'matches submitted row',len(result),'cases, exit',row['exit'])
    actual={k for k,v in result.items() if v}
    assert actual==set(row['planned']+row['also_failed'])
    for k in sorted(actual):
        print('planned' if k in row['planned'] else 'additional',k,result[k])
