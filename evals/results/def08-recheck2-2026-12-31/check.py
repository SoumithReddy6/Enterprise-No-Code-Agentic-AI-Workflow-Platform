"""Read only the M00 and M22 replay and the submitted results. Run in the scratch root."""
import ast
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

fix = Path(os.environ['E'])
previous = Path(os.environ['O'])
folder = fix / 'mutants'
fresh = Path('work')
mid = 'M22-the-value-in-the-message'
target = 'test_the_message_names_the_block_and_the_setting_and_never_the_value'
test = Path('backend/tests/test_workflow_save_limits.py')
tree = ast.parse((Path('src') / test).read_text())
case = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == target)
marker = ast.literal_eval(case.body[0].value)
assert (fresh/'summary.json').read_bytes() == (folder/'summary-m22-corrected.json').read_bytes()
results = json.loads((fresh/'summary.json').read_text())
assert results['collected'] == 152 and not results['invalid'] and list(results['rows']) == ['M00', mid]
print('Replay summary byte-identical to summary-m22-corrected.json')
sets = []
for name, row in results['rows'].items():
    assert (fresh/name/test).read_bytes() == (Path('src')/test).read_bytes()
    cases = list(ET.parse(fresh/name/'junit.xml').iter('testcase'))
    ids = {c.get('classname').replace('.', '/') + '.py::' + c.get('name') for c in cases}
    assert len(cases) == len(ids) == 152 and not row['problems']
    assert all(c.find('error') is None and c.find('skipped') is None for c in cases)
    sets.append(ids)
    failures = {c.get('name'): c.find('failure').get('message') for c in cases if c.find('failure') is not None}
    assert {str(test)+'::'+k for k in failures} == set(row['planned'] + row['also_failed'])
    assert row['exit'] == int(name == mid)
    print(name, 'exit', row['exit'], 'passed', 152-len(failures), 'failed', len(failures))
    if name == 'M00':
        assert not failures
        continue
    assert row['planned'] == [str(test)+'::'+target] and len(failures) == 5
    msg = failures[target]
    assert 'writer: system is over its limit of 20,000 characters: '+(marker*2)[:30] in msg
    assert '500 == 422' not in msg and 'NameError' not in msg
    print('Planned case reached the detail assertion. First 30 characters of synthetic setting present.')
    print('Only HTTP 500 failure:', [n for n,m in failures.items() if '500' in m])
    assert [n for n,m in failures.items() if '500' in m] == [
        'test_a_value_over_its_limit_is_refused_when_its_form_is_also_wrong[broken character]']
assert sets[0] == sets[1]
print('Same 152 unique IDs. No skip or error. Test file unchanged in both copies.')
old = json.loads((folder/'summary.json').read_text())['rows']
assert len(old[mid]['also_failed']) + len(old[mid]['planned']) == 39
assert old[mid]['planned'] == results['rows'][mid]['planned']
print('Original M22 still records 39 failures with the same planned case.')
rows = {**old, mid: results['rows'][mid]}
rule = str(test)+'::test_one_field_rule_is_measured_like_its_model'
affected=[]
for name,row in rows.items():
    if rule in row['planned'] + row['also_failed']:
        affected.append(name[:3])
        if name.startswith(('N50','N51')):
            assert row['planned']==[rule] and not row['also_failed']
assert set(affected)==set('M01 M02 M03 M04 M16 M17 M23 M35 M39 N50 N51'.split())
print('Field-rule failures:', ', '.join(affected), 'Sole failure on N50 and N51.')
marked = re.findall(r"# text changed[^\n]*\n\s*'(M\d+)", (folder/'mutants.py').read_text())
assert len(set(marked))==len(marked)==11 and 'M22' in marked
print('Edited old mutation points:', ', '.join(marked))
for stage, table, count in [(fix.parent, None, 131), (fix, rows, 152)]:
    if table is None:
        table = json.loads((stage/'mutants/summary.json').read_text())['rows']
    killed = [n for n,r in table.items() if r['verdict']=='killed']
    assert len(killed)==len(table)-2 and all(r['cases']==count and not r['problems'] for r in table.values())
    print(stage.name, 'saved mutants', len(killed), 'old',sum(n.startswith('M') for n in killed),
          'new',sum(n.startswith('N') for n in killed))
    for filename in ('parent-red','change-green'):
        lines=(stage/'tests-first'/(filename+'.txt')).read_text().splitlines()
        print(filename,next(s for s in reversed(lines) if re.match(r'^[0-9]+ (failed|passed)',s)))
    print('Saved seed totals',[(stage/'suite'/f'seed-{i}.txt').read_text().strip().splitlines()[-1].split(' warnings')[0].rsplit(',',1)[0] for i in range(5)])
    for gate in ['gate'] + (['request-enforcement'] if stage==fix else []):
        r=json.loads((stage/gate/'report.json').read_text())
        assert r['passed'] and all(item['status']=='passed' for item in r['rows'])
        print(gate,'saved passes',len(r['rows']))
        if stage==fix:
            assert all(hashlib.sha256((Path('src')/p).read_bytes()).hexdigest()==v for p,v in r['source_sha256'].items())
            print('Source hashes matching HEAD',len(r['source_sha256']))
assert (previous/'base-large.txt').read_bytes()==(previous/'head-large.txt').read_bytes()
print('Previous round-trip records identical across both builds.')
