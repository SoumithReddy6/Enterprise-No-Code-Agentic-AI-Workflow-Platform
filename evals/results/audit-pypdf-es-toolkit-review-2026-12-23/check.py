import csv,hashlib,json,collections
from pathlib import Path
e=Path('tree/evals/results/audit-pypdf-es-toolkit-2026-12-23')
rows=list(csv.reader((e/'suite/per-test-outcomes.tsv').open(),delimiter='\t'))[1:]
assert len(rows)==len(set(r[0] for r in rows))==2331
s=json.load((e/'suite/summary.json').open())
for i in range(5):
 a,b=1+2*i,2+2*i
 t=s['seed '+str(i)]
 assert all(len(r)==11 and r[a]==r[1] and r[b]==r[2] and (r[a]==r[b] or (r[a]=='-' and r[b]=='passed' and r[0].startswith('backend.tests.test_pdf_extract::'))) for r in rows)
 assert {r[0]:r[b] for r in rows if r[a]=='-'}==t['added']
 for col,k,n in [(a,'parent',2320),(b,'new',2325)]:
  counts=collections.Counter(r[col] for r in rows if r[col]!='-')
  assert counts=={'passed':n,'xfailed':6} and dict(counts,tests=n+6)==t[k]
 print(i,'2326 shared unchanged, 5 new passed, 6 xfailed')
g=json.load((e/'gate/report.json').open())
assert g['passed'] and not g['source_files_changed'] and g['head']==g['head_at_start']
assert len(g['rows'])==len(set(r['id'] for r in g['rows']))==40 and all(r['status']=='passed' for r in g['rows'])
bad=[k for k,v in g['source_sha256'].items() if not (Path('tree')/k).exists() or hashlib.sha256((Path('tree')/k).read_bytes()).hexdigest()!=v]
print('40 passed, source hashes',len(g['source_sha256']),'mismatches',bad)
def lock(d):return json.load(open(d+'/frontend/package-lock.json'))['packages']
p,q=map(lock,['parent','tree'])
assert p.keys()==q.keys()
print(len(p),[k for k in p if p[k]!=q[k]],[(k,x['dependencies']['es-toolkit']) for k,x in q.items() if 'es-toolkit' in x.get('dependencies',{})])
assert not bad
