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
old={k:v[1::2] for k,v in table(e.parent/'suite/per-test-outcomes.tsv').items() if v[1]!='-'}
new=table(e/'suite/per-test-outcomes.tsv')
assert old.keys()<=new.keys() and all(new[k]==old[k] for k in old)
add=new.keys()-old.keys()
print('original',len(old),'added',len(add),'removed 0, unchanged shared cases')
for n in range(5):
    assert Counter(v[n] for v in new.values())=={'passed':2544,'xfailed':3}
    assert all(new[k][n]=='passed' for k in add)
    assert '2544 passed, 3 xfailed' in (e/f'suite/new-{n}.txt').read_text()
print('each saved seed: 2544 passed, 3 xfailed')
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
saved={norm(s[7:].split(' - ')[0]) for s in (e/'red/red-on-3efe1a6.txt').read_text().splitlines() if s.startswith('FAILED ')}
print('fresh',Counter(a.values()),Counter(b.values()),'saved red vs fresh ID difference',len(saved^failed))
assert a.keys()==b.keys() and failed==saved and failed<=add<=b.keys() and set(b.values())=={'passed'}
Path('out/outcomes.tsv').write_text('case\tparent\thead\n'+''.join(f'{k}\t{a[k]}\t{b[k]}\n' for k in sorted(a)))
sys.argv=['mutants.py',str(Path('head').resolve()),str(Path('empty').resolve()),sys.executable]
d=runpy.run_path(str(e/'mutants/mutants.py'))['w07']
report=read(e/'mutants/summary.json')
latest=read(e/'mutants/summary-r30-r40.json')
assert report['invalid']==['R30'] and not latest['invalid']
rows={**report['rows'],**latest['rows']}
assert rows.keys()==d.MUTANTS.keys()
for mid,r in rows.items():
    assert r['planned']==d.MUTANTS[mid][-1] and r['exit']==int(bool(r['planned'])) and not r['problems']
print('saved original',Counter(x['verdict'] for x in report['rows'].values()),'first R30 exit',report['rows']['R30']['exit'])
print('saved current',Counter(x['verdict'] for x in rows.values()),'plan IDs matched, collected',report['collected'])
g=read(e/'gate/report.json')
assert all(hashlib.sha256((Path('head')/k).read_bytes()).hexdigest()==v for k,v in g['source_sha256'].items())
print('gate',Counter(r['status'] for r in g['rows']),'matching source hashes',len(g['source_sha256']))
print('storage',Counter(json.loads(s)['passed'] for s in (e/'storage/checks.txt').read_text().splitlines()))
print('enforcement',(e/'storage/request-enforcement.txt').read_text().splitlines())
def blob(p):
    raw=p.read_bytes()
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
summary=read(e/'claims/summary.json')
for report,dirs in [(read(e.parent/'claims/summary.json'),dict(before='old',cas='base',skip='base',**{'idle-before':'old','idle-after':'base'})),(summary,dict(before='base',after='head'))]:
    for side,hashes in report['git_blobs'].items():
        assert all(blob(Path(dirs[side])/file)==sha for file,sha in hashes.items())
    print('matched source blobs',list(report['git_blobs']))
passes=summary['passes_in_order']
print('order',[(c['side'],c['pass']) for c in passes])
assert len(passes)==12 and all(c['runs']==c['claims']==500 and c['workers']==16 and not c['flags'] and c['reclaims']==0 for c in passes)
assert sum(x['claims'] for x in passes)==6000
print('6000 claims, zero flags or reclaims')
for side,row in summary['sides'].items():
    cells=[c for c in passes if c['side']==side]
    assert sorted(c['pass'] for c in cells)==[1,2,3]
    t=[c['runs_per_min'] for c in cells]
    assert row['runs_per_min']==dict(min=min(t),max=max(t),median=statistics.median(t))
    assert row['lost_updates_per_claim']==round(sum(c['lost_updates'] for c in cells)/1500,2)
    for n in ['p50','p95','p99']:
        span=[c['claim_ms'][n] for c in cells]
        p=row[n+'_ms']
        assert abs(min(span)-p['min'])<.056 and abs(max(span)-p['max'])<.056
    print(side,'p95 by pass',[x['claim_ms']['p95'] for x in cells],'rates',t,'lost/claim',row['lost_updates_per_claim'])
print('pooled percentiles cannot be recomputed from per-pass percentiles: raw seconds not saved')
if Path('collected').exists():
    ids=[norm(l) for l in Path('collected').read_text().splitlines() if l.startswith('backend/tests/') and '.py::' in l]
    print('fresh collection',len(ids),'name difference',len(set(ids)^new.keys()))
    assert set(ids)==new.keys()
