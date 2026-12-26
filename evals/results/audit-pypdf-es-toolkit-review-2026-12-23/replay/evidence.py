"""Scratch root. Reconcile submitted summaries and TSV with an independent collection."""
import collections,csv,json,re,subprocess,sys,hashlib
from pathlib import Path
root=Path.cwd()
head=root/'head'
base=root/'base'
e=head/'evals/results/audit-pypdf-es-toolkit-2026-12-23'
read=lambda p:json.loads(p.read_text())
lock='frontend/package-lock.json'
a,b=read(base/lock),read(head/lock)
pkg='node_modules/es-toolkit'
assert list(a)==list(b)
assert {k for k in a if a[k]!=b[k]}=={'packages'}
pa,pb=a['packages'],b['packages']
assert pa.keys()==pb.keys() and {k for k in pa if pa[k]!=pb[k]}=={pkg}
assert pa[pkg].keys()==pb[pkg].keys() and {k for k in pa[pkg] if pa[pkg][k]!=pb[pkg][k]}=={'version','resolved','integrity'}
assert pa[pkg]['version']=='1.52.0' and pb[pkg]['version']=='1.53.1'
print(len(pb),'lock entries, changed only',pkg,'version, resolved, integrity')
consumers=[(k,kind,v[kind]['es-toolkit']) for k,v in pb.items() for kind in ('dependencies','devDependencies','optionalDependencies','peerDependencies') if 'es-toolkit' in v.get(kind,{})]
assert consumers==[('node_modules/recharts','dependencies','^1.39.3')]
assert read(root/'recharts/package.json')['version']==pb['node_modules/recharts']['version']=='3.8.0'
print(consumers)
assert 'overrides' not in read(head/'frontend/package.json')
for folder in ['backend','frontend']:
    assert read(head/folder/'audit-exceptions.json')['exceptions']==[]
for source in ['es6','lib']:
    paths=set()
    for file in (root/'recharts'/source).rglob('*.js'):
        paths.update(re.findall(r"""['"](es-toolkit[^'"]*)['"]""",file.read_text()))
    print(source,len(paths),sorted(paths))
    assert len(paths)==11 and all('/template' not in x for x in paths)
for p in (head/'frontend').rglob('*'):
    if p.suffix in ['.tsx','.ts','.js','.jsx','.mjs'] and 'node_modules' not in p.parts and 'dist' not in p.parts:
        if re.search(r"""['"](?:[^'"]*/chart(?:\.tsx)?|es-toolkit[^'"]*|recharts)['"]""",p.read_text()):
            print('reference',p.relative_to(head))
for file in (head/'backend').glob('requirements*.txt'):
    assert file.read_bytes().replace(b'pypdf==7.4.2',b'pypdf==6.21.4')==(base/file.relative_to(head)).read_bytes()
a,b=(set(Path(n+'.freeze').read_text().splitlines()) for n in ('base','head'))
assert a-b=={'pypdf==6.21.4'} and b-a=={'pypdf==7.4.2'}
print('freeze size',len(a),len(b),'only change',a-b,b-a)
for v in ['6.21.4','7.2.0','7.4.2']:
    data=read(Path(v+'.json'))['info']
    print(v,'python',data['requires_python'],'runtime requirements',[r for r in data['requires_dist'] if 'extra ==' not in r])
assert read(Path('7.2.0.json'))['info']['requires_dist']==read(Path('7.4.2.json'))['info']['requires_dist']
print('7.2.0 and 7.4.2 requirements match including extras')
report=read(e/'gate/report.json')
assert report['head']==report['head_at_start'] and report['passed'] and not report['source_files_changed']
assert all(hashlib.sha256((head/k).read_bytes()).hexdigest()==v for k,v in report['source_sha256'].items())
rows=report['rows']
assert len(rows)==len({r['id'] for r in rows})==40 and all(r['status']=='passed' for r in rows)
print('saved gate',report['head'],len(rows),'passed',len(report['source_sha256']),'hashes match',sum(r['id'].startswith('S') for r in rows),'S rows')
print('saved repository rows',[(r['name'],r['details']['exit_code']) for r in rows if r['phase']=='repository'])
suite=e/'suite'
tsv=list(csv.reader((suite/'per-test-outcomes.tsv').open(),delimiter='\t'))
assert tsv.pop(0)==['test']+[f'seed{i} {s}' for i in range(5) for s in ['parent','new']]
assert len(tsv)==len({r[0] for r in tsv})==2331
assert all(len(r)==11 and r[1:]==r[1:3]*5 for r in tsv)
counts=collections.Counter(tuple(r[1:3]) for r in tsv)
assert counts=={('passed','passed'):2320,('xfailed','xfailed'):6,('-','passed'):5}
print('all five saved seeds',counts)
summary=read(suite/'summary.json')
runs=(suite/'runs.txt').read_text()
for i in range(5):
    row=summary[f'seed {i}']
    assert not row['changed'] and not row['removed'] and row['same outcome']==2326
    assert row['added']=={r[0]:'passed' for r in tsv if r[1]=='-'}
    for label,side,n in [('base','parent',2320),('new','new',2325)]:
        assert row[side]==dict(tests=n+6,passed=n,xfailed=6)
        assert re.search(fr'{label} seed {i} exit 0 \d+s {n} passed, 6 xfailed',runs)
assert summary['result']=='pass'
print('saved summary and 10 run tails match')
frontend=(e/'frontend.txt').read_text()
assert 'pass 132' in frontend and '68 passed' in frontend and frontend.count('exit 0')==7
print('saved frontend 132 unit and 68 browser passes, seven zero exit summaries')
cmd=[sys.executable,'-m','pytest','backend/tests','--collect-only','-q','-p','no:cacheprovider']
ids=subprocess.check_output(cmd,cwd=head,text=True).splitlines()
keys=[line.split('::',1)[0][:-3].replace('/','.')+'::'+line.split('::',1)[1] for line in ids if line.startswith('backend/') and '::' in line]
# JUnit stores a test class in classname. Keep :: inside parametrized IDs unchanged.
keys=[re.sub(r"^([^:]+)::([A-Za-z_][A-Za-z_0-9]*)::",r"\1.\2::",k) for k in keys]
keys=[json.dumps(k)[1:-1] for k in keys]
print('collection' ,len(keys),'TSV missing',len(set(keys)-{r[0] for r in tsv}),'extra',len({r[0] for r in tsv}-set(keys)))
assert set(keys)=={r[0] for r in tsv} and len(keys)==2331
print(subprocess.check_output([sys.executable,'-m','scripts.check_readme_claims'],cwd=head,text=True).strip())
