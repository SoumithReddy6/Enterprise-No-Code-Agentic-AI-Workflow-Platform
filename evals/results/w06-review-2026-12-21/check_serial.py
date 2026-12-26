"""Validate the five fresh JUnit reports and compare the serial storage report to HEAD."""
import xml.etree.ElementTree as ET
from pathlib import Path
import json, hashlib

def ids(path):
    rows={}
    for case in ET.parse(path).iter('testcase'):
        key=case.get('classname')+'::'+case.get('name')
        assert key not in rows, key
        outcome='passed'
        for tag in ('skipped','failure','error'):
            child=case.find(tag)
            if child is not None:
                outcome=child.get('type',tag)
        rows[key]=outcome
    return rows
from collections import Counter
expected=None
for i in range(5):
    cases=ids('seed%d.xml'%i)
    print('seed',i,len(cases),Counter(cases.values()),'postgres parameters',sum('[postgres' in c for c in cases))
    if expected is None:
        expected=cases
        for key,status in cases.items():
            if status!='passed': print(key,status)
    else:
        print('same IDs and outcomes as seed 0', cases==expected)
    print('summary',Path('seed%d.log'%i).read_text().splitlines()[-1])
report=json.loads(Path('pg-all/report.json').read_text())
saved={r['name']:r for f in Path('head/evals/results/w06-2026-12-21/postgres').glob('report-*.json') for r in json.loads(f.read_text())['rows']}
assert {r['name'] for r in report['rows']}==set(saved) and len(report['rows'])==9
assert report['head']==report['head_at_start'] and not report['source_files_changed']
assert all(hashlib.sha256((Path('head')/k).read_bytes()).hexdigest()==v for k,v in report['source_sha256'].items())
print('serial PostgreSQL checks',len(report['source_sha256']),'hashes match HEAD')
for row in report['rows']:
    print(row['name'],row['passed'],row['seconds'],'s, saved outcome matches',saved[row['name']]['passed']==row['passed'])
    if row['name']=='postgres-stale-lease': print(row['details'])
