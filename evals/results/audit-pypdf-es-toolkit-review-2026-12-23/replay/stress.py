"""Compare default, branch coverage, reversed order and pre-existing allocation tracing."""
import sys, subprocess, os, tempfile, platform
import xml.etree.ElementTree as ET
from pathlib import Path
print(platform.system(),platform.python_version(),flush=True)
target='backend/tests/test_pdf_extract.py'
cmd=['-m','pytest','-q','-p','no:cacheprovider','--tb=short']
def run(args,**env):
    return subprocess.run([sys.executable,*args],env=dict(os.environ,**env),text=True,capture_output=True,cwd='head',timeout=100)
collection=run([*cmd,target,'--collect-only'])
ids=[i for i in collection.stdout.splitlines() if i.startswith(target+'::')]
assert len(ids)==5
for label,options,order,env in [
 ('branch coverage',['-p','pytest_cov.plugin','--cov=backend/app','--cov-branch','--cov-report=term'],ids,{'PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1'}),
 ('reversed order with debug allocator',[],ids[::-1],{'PYTHONMALLOC':'debug'}),
 ('pre-existing tracing',[],ids,{'PYTHONTRACEMALLOC':'1'}),
]:
    with tempfile.TemporaryDirectory() as d:
        xml=Path(d,'result.xml')
        result=run([*cmd,*options,*order,'--junitxml='+str(xml)],COVERAGE_FILE=str(Path(d,'cov')),**env)
        assert xml.exists(),result.stderr[-500:]+result.stdout[-600:]
        rows=list(ET.parse(xml).iter('testcase'))
        assert len(rows)==5 and all(c.find('error') is None and c.find('skipped') is None for c in rows),result.stdout[-800:]
        print(label, 'exit',result.returncode,'cases',len(rows),flush=True)
        for c in rows:
            f=c.find('failure')
            print(c.get('name'), f.get('message').splitlines()[0] if f is not None else 'PASS',flush=True)
