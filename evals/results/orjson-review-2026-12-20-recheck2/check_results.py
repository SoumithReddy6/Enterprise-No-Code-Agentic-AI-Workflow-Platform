from collections import Counter
from pathlib import Path
import json, os, subprocess, xml.etree.ElementTree as ET
s=Path.cwd()
evidence=s/'head/evals/results/orjson-review-2026-12-20/mutants/r1-recheck'
test='backend/tests/test_pip_audit_gate.py'
def read(path):
    return json.loads(path.read_text())
def check(label,code,invalid):
    data=read(s/label/'summary.json')
    assert data['invalid']==invalid and data['fatal']==[],label
    assert (s/label/'output.txt').read_text().strip().endswith('driver exit '+str(code)),label
    assert all(r['verdict']==('INVALID' if key in invalid else ('killed' if r['planned'] else 'passes')) for key,r in data['rows'].items())
    if label!='parent-identity':
        assert data['junit_ids_equal_collected'] is True
        assert read(s/label/'case-ids.json')==read(evidence/'case-ids.json')
    print(label,'driver exit',code,'invalid',invalid)
    return data
# Independently collect node IDs and compare the raw JUnit (classname, name) pairs.
p=subprocess.run([str(s/'venv/bin/python'),'-B','-m','pytest',test,'--collect-only','-q','-p','no:cacheprovider'],
                 cwd=s/'head',env=dict(os.environ,DATA_DIR=str(s/'verify-data')),text=True,capture_output=True,timeout=30,check=True)
(s/'collection.txt').write_text(p.stdout)
ids=[line for line in p.stdout.splitlines() if line.startswith(test+'::')]
assert len(ids)==len(set(ids))==55
expected_pairs=Counter()
for node in ids:
    path,*classes,leaf=node.split('::')
    expected_pairs[('.'.join([path[:-3].replace('/','.'),*classes]),leaf)]+=1
print('Independent collection:',len(ids),'unique,',sum('[' in n for n in ids),'parametrized')
assert sorted(ids)==read(s/'normal/case-ids.json')['collected']==read(s/'normal/case-ids.json')['junit']
normal=check('normal',0,[])
assert normal==read(evidence/'summary.json')
assert set(normal['rows'])=={'M00','M01','M02','M04','M05','M06','M07','M08'}
for row in ['collect',*normal['rows']]:
    raw=list(ET.parse(s/'normal'/row/'junit.xml').iter('testcase'))
    pairs=Counter((case.attrib['classname'],case.attrib['name']) for case in raw)
    assert pairs==expected_pairs,row
    assert not any(c.find('skipped') is not None or c.find('error') is not None for c in raw)
    failures=[test+'::'+c.attrib['name'] for c in raw if c.find('failure') is not None]
    if row=='collect':
        assert not failures
    else:
        entry=normal['rows'][row]
        assert entry['failed']==entry['planned']==failures
        assert entry['exit']==int(bool(failures)) and entry['passed']==55-len(failures)
    print(row,'55 raw JUnit pairs matched; failed IDs:',failures)
print('Normal summary and case lists match saved evidence.')
for fault in ['skip-M00','exit1-M04','exit0-M05','deselect-M02','same-leaf-M04']:
    report=check(fault,1,[fault.split('-')[-1]])
    assert report==read(evidence/'adverse'/(fault+'-summary.json')),fault
print('All five adverse summaries match saved evidence.')
for label in ['parent-identity','identity']:
    parent=label=='parent-identity'
    result=check(label,int(not parent),[] if parent else ['M04'])
    row=result['rows']['M04']
    assert row['cases']==row['passed']==55 and row['exit']==0
    assert row['verdict']==('passes' if parent else 'INVALID')
    print(label,'M04:',row)
    if not parent:
        assert 'TestReviewReplacement::test_clean_report_passes' in str(row['problems'])
check('extended',1,['M00','M02','M04','M05','M06','M07','M08'])
more=check('more',1,['M01','M02','M04'])
for label in more['invalid']:
    print(label,more['rows'][label]['problems'])
assert 'TestOther::TestNested::test_backend_requirements_do_not_pin_orjson' in str(more['rows']['M01']['failed'])
assert 'unmapped:' in str(more['rows']['M02']['failed'])
assert 'altered::expiry' in str(more['rows']['M04']['problems'])
print('PASS')
