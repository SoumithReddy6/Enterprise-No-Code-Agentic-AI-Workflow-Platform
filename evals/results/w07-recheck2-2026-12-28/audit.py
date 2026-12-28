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
old=table(e.parent/'review-fix/suite/per-test-outcomes.tsv')
new=table(e/'suite/per-test-outcomes.tsv')
assert old.keys()<=new.keys() and all(new[k]==old[k] for k in old)
add=new.keys()-old.keys()
print('original',len(old),'added',len(add),'removed 0, unchanged shared cases')
for n in range(5):
    assert Counter(v[n] for v in new.values())=={'passed':2625,'xfailed':3}
    assert all(new[k][n]=='passed' for k in add)
    assert '2625 passed, 3 xfailed' in (e/f'suite/new-{n}.txt').read_text()
print('each saved seed: 2625 passed, 3 xfailed')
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
if Path('head-rest.xml').exists():
    for tree,c in [('red',a),('head',b)]:
        rest=cases(tree+'-rest')
        assert not rest.keys()&c.keys() and len(rest)==20 and set(rest.values())=={'passed'}
        c.update(rest)
failed={k for k,v in a.items() if v=='failed'}
saved={norm(s[7:].split(' - ')[0]) for s in (e/'red/red-on-9f58467.txt').read_text().splitlines() if s.startswith('FAILED ')}
print('fresh',Counter(a.values()),Counter(b.values()),'saved red vs fresh ID difference',len(saved^failed))
assert a.keys()==b.keys() and failed==saved and failed<=add<=b.keys() and set(b.values())=={'passed'}
Path('out/outcomes.tsv').write_text('case\tparent\thead\n'+''.join(f'{k}\t{a[k]}\t{b[k]}\n' for k in sorted(a)))
sys.argv=['mutants.py',str(Path('head').resolve()),str(Path('empty').resolve()),sys.executable]
m=runpy.run_path(str(e/'mutants/mutants.py'))
d=m['w07']
rows={}
for name in ['summary','summary-s41-repeat','summary-s42','summary-page']:
    r=read(e/('mutants/'+name+'.json'))
    print(name,r['collected'],Counter(v['verdict'] for v in r['rows'].values()))
    assert r['invalid']==(['S42'] if name=='summary-s42' else [])
    rows.update(r['rows'])
assert rows.keys()==set(m['RUN']+['S42'])
for mid,r in rows.items():
    assert r['planned']==d.MUTANTS[mid][-1] and r['exit']==int(bool(r['planned']) and mid!='S42') and bool(r['problems'])==(mid=='S42'),mid
for mid,(_,p,t,_,ids) in d.MUTANTS.items():
    if p:assert (Path('head')/p).read_text().count(t)==1 and ids
print('saved current',Counter(x['verdict'] for x in rows.values()),'matched plans, mutation sites checked',len(d.MUTANTS))
o=read(e.parent/'review-fix/mutants/summary.json')['rows']
extra=read(e.parent/'review-fix/mutants/summary-r30-r40.json')['rows']
assert o['R30']['exit']==0 and o['R30']['verdict']=='INVALID'
print('first fix variants incl original R30',Counter(x['verdict'] for x in list(o.values())+list(extra.values()) if x['planned']))
g=read(e/'gate/report.json')
assert all(hashlib.sha256((Path('head')/k).read_bytes()).hexdigest()==v for k,v in g['source_sha256'].items())
print('gate',Counter(r['status'] for r in g['rows']),'matching source hashes',len(g['source_sha256']))
print('storage',Counter(json.loads(s)['passed'] for s in (e/'storage/checks.txt').read_text().splitlines()))
print('enforcement',(e/'storage/request-enforcement.txt').read_text().splitlines())
def blob(p):
    raw=p.read_bytes()
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
import subprocess,tempfile
for n in (1,2):
    s=e/f'claims/session-{n}'
    reports=read(s/'passes.json')
    assert len(reports)==6
    with tempfile.TemporaryDirectory() as tmp:
        for name,r in reports.items():
            tree='head' if r['side']=='after' else 'base'
            assert all(blob(Path(tree)/k)==v for k,v in r['git_blobs'].items())
            c,=r['cells']
            assert c['workers']==16 and r['strategy']=='skip_locked' and c['claims']==c['runs']==len(c['seconds'])==500 and not c['flags'] and not c['reclaims'] and not c['lost_updates']
            p=Path(tmp)/name;p.mkdir();(p/'claims.json').write_text(json.dumps(r))
        subprocess.run([sys.executable,str(e/'claims/summarize.py'),tmp,tmp],check=True,capture_output=True)
        for f in ['summary.json','tables.md','passes.json']:assert (Path(tmp)/f).read_bytes()==(s/f).read_bytes()
    print('session',n,'matching blobs, 3000 claims, no flags, reclaims or lost updates. Three files identical')
    for line in (s/'tables.md').read_text().splitlines()[2:]:
        assert line.replace('| 0.0 |','| 0 |').replace('| ',f'| {n} | ',1) in (e/'README.md').read_text()
        print(line)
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
if Path('variants/S42/out.xml').exists():
    verdicts=Counter()
    for mid,r in rows.items():
        cases=d.cases(Path('variants')/mid/'out.xml')
        ids=r['planned'] or sorted({i for other in rows if d.MUTANTS[mid][0]==d.MUTANTS[other][0] for i in d.MUTANTS[other][-1]})
        assert cases and cases.keys()==set(ids) and set(cases.values())==({'failed'} if r['verdict']=='killed' else {'passed'}),mid
        verdicts['survived' if mid=='S42' else r['verdict']]+=1
    print('Fresh replay',verdicts)
