"""From scratch root, after replay and the head and base pytest runs."""
from pathlib import Path
import xml.etree.ElementTree as ET
import json, re
def cases(file):
    rows={}
    for c in ET.parse(file).iter('testcase'):
        key=c.attrib['classname'].replace('.','/')+'.py::'+c.attrib['name']
        assert key not in rows
        assert c.find('skipped') is None and c.find('error') is None
        fail=c.find('failure')
        rows[key] = None if fail is None else fail.attrib['message'].splitlines()[0][:105]
    assert len(rows)==27
    return rows
src=Path('head/evals/results/w06-2026-12-21')
expected=cases('head.xml')
assert not any(expected.values())
base=cases('base.xml')
assert set(base)==set(expected)
actual={k for k,v in base.items() if v}
red=set(re.findall(r'^FAILED (backend/\S+)', (src/'red-d119f8e.txt').read_text(),re.M))
assert actual==red and len(actual)==23, (actual-red,red-actual)
print('parent failures match 23/23 IDs, passes',sorted(set(base)-red))
print('HEAD all 27 passed')
s=json.loads(Path('mut/summary.json').read_text())
print('serial summary byte-identical to saved summary:',Path('mut/summary.json').read_bytes()==(src/'mutants/summary.json').read_bytes())
assert len(s['rows'])==16
for mid,item in s['rows'].items():
    rows=cases(Path('mut')/mid/'junit.xml')
    assert set(rows)==set(expected)
    failed={k for k,v in rows.items() if v}
    assert failed==set(item['planned']+item['also_failed'])
    print(mid, item['verdict'], 'exit',item['exit'],'cases',len(rows))
    for k in sorted(failed):
        print('  ', 'planned' if k in item['planned'] else 'additional',k,rows[k])
