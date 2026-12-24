"""Run at scratch root after submitted driver. Two dedicated scratch repos."""
from pathlib import Path
import os, subprocess as sp, shutil, sys, xml.etree.ElementTree as ET
for label in ('control','partial'):
    d=Path(label)
    shutil.copytree('head',d)
    worker=d/'backend/app/worker.py'
    if label=='partial':
        expr='timeout=max(0.0, due - time.monotonic())'
        change='timeout=0.0 if time.monotonic() >= due else due - beat_started'
        src=worker.read_text()
        assert src.count(expr)==1
        worker.write_text(src.replace(expr,change))
    shutil.copyfile('out/probe_interval.py',d/'backend/tests/test_review_interval.py')
    for cmd in (['init','-q'],['add','-A'],['-c','user.name=review','-c','user.email=review@local','commit','-qm',label]):
        sp.run(['git',*cmd],cwd=d,check=True)
    for subset,args in [('submitted',['backend/tests/test_worker_supervision.py','-k','heartbeat_interval or used_most']),('probe',['backend/tests/test_review_interval.py'])]:
        path=Path.cwd()/f'{label}-{subset}.xml'
        rc=sp.run([sys.executable,'-m','pytest',*args,'-q','-s','-p','no:cacheprovider','--tb=line',f'--junitxml={path}'],cwd=d,capture_output=True,text=True)
        Path(f'{label}-{subset}.log').write_text(rc.stdout+rc.stderr)
        cases=list(ET.parse(path).iter('testcase'))
        assert len(cases)==(6 if subset=='submitted' else 2)
        assert all(c.find('skipped') is None and c.find('error') is None for c in cases)
        print(label,subset,'exit',rc.returncode,'cases',len(cases),flush=True)
        for c in cases: print(c.get('name'), 'passed' if c.find('failure') is None else 'failed')
        for line in rc.stdout.splitlines():
            if 'upper jitter' in line: print(line[line.index('duration'):])
