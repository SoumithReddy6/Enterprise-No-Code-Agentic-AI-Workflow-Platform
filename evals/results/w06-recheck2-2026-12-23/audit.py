"""Offline checks. Run in scratch HEAD."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
from statistics import median
import tempfile, subprocess, json, shutil, sys
p=Path('evals/results/w06-2026-12-21')
fix=p/'recheck-fix'
def read(path):
    return json.loads(path.read_text())
steps=(fix/'serial-order.txt').read_text().splitlines()
last=''
for start,end in zip(steps[::2],steps[1::2]):
    task,_,t=start.split()
    name,_,rc,u=end.split()
    assert last<=t<=u and name==task and rc=='0'
    print(name,t,u,'exit',rc)
    last=u
for name in sorted((fix/'suite').glob('seed*.txt')):
    line=name.read_text().splitlines()[-1]
    assert line.startswith('2318 passed, 6 xfailed')
    print(name.name,line)
for name in ('gate','postgres'):
    r=read(fix/name/'report.json')
    assert r['passed'] and not r['source_files_changed'] and r['head']==r['head_at_start']
    assert all(sha256(Path(k).read_bytes()).hexdigest()==v for k,v in r['source_sha256'].items())
    def utc(t):
        return datetime.fromtimestamp(t,timezone.utc).isoformat() if type(t)==float else t
    print(name,r['head'],utc(r['started_at']),utc(r['completed_at']),len(r['source_sha256']),'source hashes match')
    rows=r['rows']
    if name=='gate':
        assert len({x['id'] for x in rows})==len(rows)==40 and all(x['status']=='passed' for x in rows)
        print('passed',len(rows))
        for x in rows:
            if x['id'] in ('S24','S28'):
                print(x['id'],{k:v for k,v in x['details'].items() if 'seconds' in k})
    else:
        assert len({x['name'] for x in rows})==len(rows)==9 and all(x['passed'] for x in rows)
        print('passed',len(rows))
        for x in rows:
            if x['name']=='postgres-stale-lease': print(x['details']['refused_operations'])
m=read(fix/'mutants.json')
assert not m['invalid'] and m['collected']==35
print('saved mutations',Counter(r['verdict'] for r in m['rows'].values()))
for k,r in m['rows'].items():
    assert r['cases']==35 and not r['problems'] and r['exit']==int(bool(r['planned']))
load=p/'load'
with tempfile.TemporaryDirectory() as d:
    copy=Path(d)/'load'
    shutil.copytree(load,copy)
    subprocess.run([sys.executable,str(copy/'summarize.py')],check=True,stdout=subprocess.DEVNULL)
    assert (copy/'summary.json').read_bytes()==(load/'summary.json').read_bytes()
    print('regenerated load summary matches byte for byte')
cells=[]
for raw in sorted(load.glob('*/results.json')):
    result=read(raw)
    side=raw.parent.name.split('-')[0]
    for c in result['cells']:
        assert not c['flags'] and not c['reclaims'] and c['statuses']=={'success':c['runs']} and c['completed']==c['runs']
        cells.append((side,c))
        if c['latency_ms']:
            calls,=[s['calls'] for s in c['statements'] if s['query'].startswith('UPDATE execution_jobs SET lease_until=')]
            n=c['runs']
            print(side,'beats',calls,'runs',n,'per run',calls/n,'per second',round(calls/n/c['claim_to_finish']['p50'],3),'all commits/run',c['commits_per_run'])
print('cells',Counter(s for s,_ in cells),'successful runs',sum(c['runs'] for _,c in cells))
for row in read(load/'summary.json')['drain']:
    chosen=[c for side,c in cells if side==row['side'] and c['workflow']==row['workflow'] and c['workers']==row['workers'] and not c['latency_ms']]
    assert len(chosen)==3 and median(c['runs_per_min'] for c in chosen)==row['median_runs_per_min']
    print(row['workflow'],row['workers'],row['side'],row['median_runs_per_min'])
