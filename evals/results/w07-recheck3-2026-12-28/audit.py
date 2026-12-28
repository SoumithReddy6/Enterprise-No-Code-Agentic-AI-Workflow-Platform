from pathlib import Path
import json,sys,os,runpy,hashlib,statistics,re
from collections import Counter
from xml.etree import ElementTree as ET
e=Path(os.environ['E'])
def read(p):return json.loads(p.read_text())
def table(p):
    rows=p.read_text().splitlines()[1:]
    result={k:v for k,*v in (s.split('\t') for s in rows)}
    assert len(result)==len(rows)
    return result
old=table(e.parent/'review-fix-2/suite/per-test-outcomes.tsv')
new=table(e/'suite/per-test-outcomes.tsv')
assert old.keys()<=new.keys() and all(new[k]==old[k] for k in old)
add=new.keys()-old.keys()
print('original',len(old),'added',len(add),'removed 0, unchanged shared cases')
for n in range(5):
    assert Counter(v[n] for v in new.values())=={'passed':2694,'xfailed':3}
    assert all(new[k][n]=='passed' for k in add)
    assert '2694 passed, 3 xfailed' in (e/f'suite/new-{n}.txt').read_text()
print('each saved seed: 2694 passed, 3 xfailed')
def norm(n):
    f,name=n.split('.py::',1)
    a,sep,b=name.partition('[')
    *cls,leaf=a.split('::')
    return json.dumps('.'.join([f.replace('/','.'),*cls])+'::'+leaf+sep+b)[1:-1]
def cases(f):
    result={}
    for r in ET.parse(f+'.xml').iter('testcase'):
        k=r.get('classname')+'::'+r.get('name')
        assert k not in result and r.find('skipped') is None and r.find('error') is None
        result[k]='failed' if r.find('failure') is not None else 'passed'
    return result
a,b=cases('red'),cases('head')
failed={k for k,v in a.items() if v=='failed'}
saved={norm(s[7:].split(' - ')[0]) for s in (e/'red/red-on-9d0d5e8.txt').read_text().splitlines() if s.startswith('FAILED ')}
print('fresh',Counter(a.values()),Counter(b.values()),'saved red vs fresh ID difference',len(saved^failed))
assert a.keys()==b.keys() and failed==saved and add<=b.keys() and len(failed&add)==53 and len(add)==69
assert len(failed-add)==9 and all('test_a_wrong_type_in_any_field' in x for x in failed-add)
print('parent failures on new tests',len(failed&add),'previous table IDs',len(failed-add))
assert set(b.values())=={'passed'}
Path('out/outcomes.tsv').write_text('case\tparent\thead\n'+''.join(f'{k}\t{a[k]}\t{b[k]}\n' for k in sorted(a)))
sys.argv=['mutants.py',str(Path('head').resolve()),str(Path('empty').resolve()),sys.executable]
m=runpy.run_path(str(e/'mutants/mutants.py'))
d=m['w07']
r=read(e/'mutants/summary.json')
rows=r['rows']
assert r['invalid']==['T09']
print('saved collected',r['collected'],'retired',len(m['RETIRED']),'retained earlier',len(m['EARLIER'])-len(m['AGAIN']))
assert rows.keys()==set(m['RUN']+['T09'])
for mid,r in rows.items():
    assert r['planned']==d.MUTANTS[mid][-1] and r['exit']==int(bool(r['planned']) and mid!='T09') and bool(r['problems'])==(mid=='T09'),mid
for mid,(_,p,t,_,ids) in d.MUTANTS.items():
    if p:assert (Path('head')/p).read_text().count(t)==1 and ids
print('saved current',Counter(x['verdict'] for x in rows.values()),'matched plans, mutation sites checked',len(d.MUTANTS))
g=read(e/'gate/report.json')
assert all(hashlib.sha256((Path('head')/k).read_bytes()).hexdigest()==v for k,v in g['source_sha256'].items())
print('gate',Counter(r['status'] for r in g['rows']),'matching source hashes',len(g['source_sha256']))
print('storage',Counter(json.loads(s)['passed'] for s in (e/'storage/checks.txt').read_text().splitlines()))
print('enforcement',(e/'storage/request-enforcement.txt').read_text().splitlines())
if Path('collected').exists():
    ids=[norm(l) for l in Path('collected').read_text().splitlines() if l.startswith('backend/tests/') and '.py::' in l]
    print('fresh collection',len(ids),'name difference',len(set(ids)^new.keys()))
    assert set(ids)==new.keys()

problems=Counter()
for case in ET.parse('red.xml').iter('testcase'):
    f=case.find('failure')
    if f is None:continue
    msg=re.sub(r'[0-9a-f]{8,}', '<id>',f.get('message').splitlines()[0])
    problems[case.get('name').split('[')[0],msg[:138]]+=1
Path('out/red-reasons.txt').write_text(''.join(f'{n} {k} {msg}\n' for (k,msg),n in problems.items()))
if Path('variants/T09/out.xml').exists():
    verdicts=Counter()
    for mid,r in rows.items():
        cases=d.cases(Path('variants')/mid/'out.xml')
        ids=r['planned'] or sorted({i for other in rows if d.MUTANTS[mid][0]==d.MUTANTS[other][0] for i in d.MUTANTS[other][-1]})
        assert cases and cases.keys()==set(ids) and set(cases.values())==({'failed'} if r['verdict']=='killed' else {'passed'}),mid
        verdicts['survived' if mid=='T09' else r['verdict']]+=1
    print('Fresh replay',verdicts)
console=(e/'mutants/console.txt').read_text().splitlines()
assert len(console)==len(rows) and len(set(s.split()[0] for s in console))==len(rows)
for line in console:
    mid=line.split()[0]
    r=rows[mid]
    n=(len(r['planned'])+len(r['also_failed'])) if r['verdict']=='killed' else 0
    assert line.startswith(f"{mid} {r['verdict']} {n} failed of {r['cases']} "),mid
print('saved console counts match all',len(console),'rows')
checks=[json.loads(s) for s in (e/'storage/checks.txt').read_text().splitlines()]
assert len({c['name'] for c in checks})==len(checks)==16 and all(c['passed'] for c in checks)
print('storage IDs',[c['name'] for c in checks])
print('saved check_postgres',(e/'storage/check-postgres.txt').read_text().strip())
for file,prefix in [('storage','179907fe9d4e'),('worker','314a390b1f8a')]:
    v=Path('head/backend/app/'+file+'.py').read_bytes()
    h=hashlib.sha1(b'blob '+str(len(v)).encode()+bytes([0])+v).hexdigest()
    print(file,h)
    assert h.startswith(prefix)
if Path('variants/T09/out.xml').exists():
    print('fresh JUnit, first line of failure by type')
    with Path('out/kill-reasons.txt').open('w') as f:
        for mid in rows:
            kinds=Counter()
            for x in ET.parse(f'variants/{mid}/out.xml').iter('failure'):
                s=x.get('message').splitlines()[0]
                if s.startswith('AssertionError: assert '):s='assertion mismatch'
                s=re.sub(r'[0-9a-f]{8,}', '<id>',s)
                kinds[s[:95]]+=1
            print(mid,dict(kinds),file=f)
