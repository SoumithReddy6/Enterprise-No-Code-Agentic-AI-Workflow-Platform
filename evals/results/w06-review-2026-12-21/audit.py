"""From scratch head/ run python ../out/audit.py. The sibling base/ is the parent archive."""
import ast
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess, sys, tempfile, shutil

p = Path('evals/results/w06-2026-12-21')
def read(name):
    return json.loads((p/name).read_text())

for f in ('test_durable', 'test_parallel_accounting'):
    def assertions(root):
        tree = ast.parse((Path(root)/'backend/tests'/f'{f}.py').read_text())
        return [ast.dump(n) for n in ast.walk(tree) if isinstance(n, ast.Assert)]
    before, after = assertions('../base'), assertions('.')
    assert sorted(before) == sorted(after)
    print(f, 'unchanged assertions (file)', len(after))
for file in ('storage', 'approvals'):
    for fn in ast.walk(ast.parse(Path(f'backend/app/{file}.py').read_text())):
        if not isinstance(fn, ast.FunctionDef): continue
        body = ast.unparse(fn)
        if '._fence(' in body:
            session = next(s for s in fn.body if isinstance(s, ast.With))
            first = ast.unparse(session.body[0]).splitlines()[0]
            assert '._fence(' in first
            print(f'{file}.{fn.name}', session.body[0].lineno, first, 'commit sites', body.count('.commit()'))
for file in sorted((p/'suite').glob('*.txt')):
    summary = file.read_text().splitlines()[-2:]
    assert summary[0].startswith('2307 passed, 6 xfailed') and summary[1]=='exit 0'
    print(file.name, *summary)
for file in sorted((p/'gate').glob('*.json')) + sorted((p/'postgres').glob('report*.json')):
    report = json.loads(file.read_text())
    assert report['head_at_start']==report['head'] and not report['source_files_changed']
    assert all(sha256(Path(k).read_bytes()).hexdigest()==v for k,v in report['source_sha256'].items())
    rows = report['rows']
    def utc(x):
        return datetime.fromtimestamp(x, timezone.utc).isoformat() if isinstance(x, float) else x
    print(file.name, utc(report['started_at']), utc(report['completed_at']), len(report['source_sha256']), 'source hashes match')
    if 'id' in rows[0]:
        print(Counter(r['status'] for r in rows), [r['id'] for r in rows if r['status']!='passed'])
        if report['passed']:
            assert len({r['id'] for r in rows}) == 40
            for r in rows:
                if r['id'] in ('S15','S16','S24','S28'):
                    print(r['id'], r['status'], {k:v for k,v in r['details'].items() if 'lease' in k or 'seconds' in k})
    else:
        assert report['passed'] and all(r['passed'] for r in rows)
        print('passed', [r['name'] for r in rows])
        for r in rows:
            if r['name']=='postgres-stale-lease': print(r['details']['refused_operations'])
for name in ('run1-weak-guard', 'summary'):
    result = read('mutants/'+name+'.json')
    print(name, result['collected'], 'invalid', result['invalid'], Counter(r['verdict'] for r in result['rows'].values()))
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)/'load'
    shutil.copytree(p/'load', d)
    subprocess.run([sys.executable, str(d/'summarize.py')], stdout=subprocess.DEVNULL, check=True)
    assert (d/'summary.json').read_bytes()==(p/'load/summary.json').read_bytes()
    print('regenerated summary.json byte identical')
summary = read('load/summary.json')
total = []
last = ''
for name in ('before-beat','after-beat','before-1','after-1','after-2','before-2','before-3','after-3'):
    report = read(f'load/{name}/results.json')
    assert report['started_at'] > last and not report['dirty']
    last = report['completed_at']
    cells = report['cells']
    side = name.split('-')[0]
    print(name, report['started_at'], last, report['commit'][:7], len(cells), 'cells', sum(c['runs'] for c in cells),'runs')
    for c in cells:
        assert c['statuses']=={'success': c['runs']} and c['completed']==c['success_events']==c['runs']
        assert not any((c['flags'],c['reclaims'],c['double_successes'],c['errors']))
        assert round(60*c['completed']/c['drain_seconds'],1)==c['runs_per_min']
        total.append((side,c))
        if c['latency_ms']:
            beat, = [x for x in c['statements'] if x['query'].startswith('UPDATE execution_jobs SET lease_until=')]
            assert beat['calls']==beat['rows']
            per_run = beat['calls']/c['runs']
            rate = round(per_run/c['claim_to_finish']['p50'],3)
            assert rate == summary['heartbeat'][side]['commits_per_second_per_active_run']
            print('heartbeat calls',beat['calls'],'per run',per_run,'rate using p50',rate,'all commits/run', c['commits_per_run'],'all rollbacks/run',c['rollbacks_per_run'])
print('cells',len(total),'runs',sum(c['runs'] for _,c in total),'all successful, no flags, no reclaims')
for workflow in ('w3','w20'):
    for workers in (4,16):
        samples=[]
        for side in ('before','after'):
            group = [c for s,c in total if s==side and c['workflow']==workflow and c['workers']==workers and not c['latency_ms']]
            rates = sorted(c['runs_per_min'] for c in group)
            assert len(rates)==3
            print(workflow,workers,side,rates,'median commits/run',median(c['commits_per_run'] for c in group))
            samples.append(rates)
        a,b=samples
        print('median change %',round(100*(median(b)/median(a)-1),2),'ranges overlap',max(a)>=min(b) and max(b)>=min(a))
