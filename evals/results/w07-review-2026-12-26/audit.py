"""Cross-check saved artifacts with the archived sources, new JUnit and collection."""
import json,os,hashlib,tempfile,subprocess,sys,runpy
from collections import Counter
from xml.etree import ElementTree as ET
from pathlib import Path
a,e=map(lambda key:Path(os.environ[key]),('A','E'))
read=lambda path:json.loads(path.read_text())
m=read(a/'mutants.json')
assert len(m)==9 and all(x['cases run']==6 and set(x['planned'])<=set(x['failed']) for x in m.values())
print('A mutants',Counter(x['result'] for x in m.values()))
for s in range(5):
    r=read(a/'suite/summary.json')[f'seed {s}']
    assert r['same outcome']==2331 and r['new']['passed']==2326 and r['new']['xfailed']==6
    assert f'new seed {s} exit 0' in (a/'suite/runs.txt').read_text()
print('A five saved seeds: 2331 shared unchanged, 2326 passed and 6 xfailed')
raw=(e/'suite/per-test-outcomes.tsv').read_text().splitlines()[1:]
rows={json.loads('"'+k+'"'):t for k,*t in (line.split('\t') for line in raw)}
assert len(rows)==len(raw)==2411
for i in range(5):
    outcomes=Counter((v[2*i],v[2*i+1]) for v in rows.values())
    assert outcomes=={('passed','passed'):2326,('xfailed','xfailed'):3,('xfailed','-'):3,('-','passed'):79}
    assert all(v[:2]==v[2*i:2*i+2] for v in rows.values())
    for tree,n,x in [('base',2326,6),('new',2405,3)]:assert f'{n} passed, {x} xfailed' in (e/f'suite/{tree}-{i}.txt').read_text()
print('B each of 5 seeds',outcomes)
def norm(name):
    f,t=name.split('.py::',1)
    name,sep,param=t.partition('[')
    *classes,leaf=name.split('::')
    return '.'.join([f.replace('/','.'),*classes])+'::'+leaf+sep+param
def cases(tree):
    d={}
    for case in ET.parse(tree+'.xml').iter('testcase'):
        k=case.get('classname')+'::'+case.get('name')
        assert k not in d and case.find('error') is None and case.find('skipped') is None
        d[k]=case.find('failure') is not None
    return d
r,b=cases('red'),cases('head')
failed={k for k,v in r.items() if v}
added={k for k,v in rows.items() if v[0]=='-'}
assert r.keys()==b.keys() and not any(b.values()) and failed<=added<=r.keys()
assert failed=={norm(x[7:].split(' - ')[0]) for x in (e/'tests-first/red-on-parent-bacd066.txt').read_text().splitlines() if x.startswith('FAILED ')}
print('fresh red/head selected',len(b),'added',len(added),'exact failed ID match',len(failed),'head failures',sum(b.values()))
Path('out/red-green.tsv').write_text('case\tparent\tHEAD\n'+''.join(f"{k}\t{'failed' if r[k] else 'passed'}\tpassed\n" for k in sorted(b)))
sys.argv=['mutants.py',str(Path('head').resolve()),str(Path('unused').resolve()),sys.executable]
plan=runpy.run_path(str(e/'mutants/mutants.py'))['MUTANTS']
data=read(e/'mutants/summary.json')
serial=read(e/'mutants/claim-rows-serial.json')
assert not data['invalid'] and not serial['invalid']
assert len(serial['rows'])==26 and all(data['rows'][k]==x for k,x in serial['rows'].items())
assert plan.keys()==data['rows'].keys()
for k,x in data['rows'].items():
    assert not x['problems'] and set(x['planned'])==set(plan[k][-1]) and x['exit']==int(bool(x['planned']))
print('saved W07 exact plan',Counter(x['verdict'] for x in data['rows'].values()),'serial claim rows identical',len(serial['rows']))
g=read(e/'gate/report.json')
assert all(hashlib.sha256((Path('head')/k).read_bytes()).hexdigest()==v for k,v in g['source_sha256'].items())
print('deployed',Counter(x['status'] for x in g['rows']), 'matched source hashes',len(g['source_sha256']))
checks=[json.loads(s) for s in (e/'storage/checks.txt').read_text().splitlines() if s.startswith('{"name"')]
assert all(x['passed'] for x in checks)
print('storage',len(checks),[x['name'] for x in checks])
print('request enforcement',[s for s in (e/'storage/request-enforcement.txt').read_text().splitlines() if s.endswith('passed')])
c=e/'claims'
passes=read(c/'passes.json')
order=sorted(passes,key=lambda k:passes[k]['started_at'])
assert all(passes[k]['completed_at']<=passes[j]['started_at'] for k,j in zip(order,order[1:]))
print('timing order',order)
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    for k,d in passes.items():
        (t/k).mkdir()
        (t/k/'claims.json').write_text(json.dumps(d))
        for name,sha in d['git_blobs'].items():
            src=(Path('base' if 'before' in k else 'head')/name).read_bytes()
            assert hashlib.sha1(b'blob '+str(len(src)).encode()+b'\0'+src).hexdigest()==sha
        for cell in d['cells']:
            assert cell['claims']==cell['runs']==len(cell['seconds'])==500 and not cell['flags'] and not cell['reclaims']
    result=subprocess.check_output([sys.executable,str(c/'summarize.py'),tmp,str(t/'computed.json')])
    assert (t/'computed.json').read_bytes()==(c/'summary.json').read_bytes() and result==(c/'tables.md').read_bytes()
    print('timing blobs match and both files byte identical')
    print(result.decode().strip())
if Path('collected').exists():
    names=[norm(s) for s in Path('collected').read_text().splitlines() if s.startswith('backend/tests/') and '.py::' in s]
    expected={k for k,v in rows.items() if v[1]!='-'}
    print('collected',len(names),'diff',len(expected^set(names)))
    assert expected==set(names)
