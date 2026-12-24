"""From the scratch root. Use the three unpacked wheels in separate processes."""
import os, platform, sys, subprocess, re, tempfile
from pathlib import Path
import xml.etree.ElementTree as ET
root = Path.cwd()
test = 'backend/tests/test_pdf_extract.py'
prefix = 'test_oversized_character_map_is_refused_before_it_is_split'
cases = [prefix+'['+name+']' for name in ['bfchar','bfrange','bfchar-delimited']] + ['test_decoded_page_content_is_not_kept_after_its_page','test_ascii85_page_content_is_decoded_in_bounded_memory']
print(platform.system(),platform.machine(),platform.python_version(),flush=True)
for ver, start in [('6.21.4',0),('7.2.0',2),('7.4.2',5)]:
    folder = 'base' if start == 0 else 'head'
    env = dict(os.environ, PYTHONPATH=str(root/ver)+os.pathsep+os.environ.get('PYTHONPATH',''))
    def run(*args):
        return subprocess.run([sys.executable,*args],env=env,cwd=folder,text=True,capture_output=True,timeout=110)
    check=run('-c','import pypdf; print(pypdf.__version__,pypdf.__file__)')
    assert check.stdout.strip().split() == [ver,str(root/ver/'pypdf/__init__.py')], check.stderr
    with tempfile.TemporaryDirectory() as tmp:
        result=run('-m','pytest',test,'-q','-p','no:cacheprovider','--tb=short','--junitxml='+tmp+'/tests.xml')
        if not Path(tmp,'tests.xml').exists(): raise RuntimeError(result.stderr+result.stdout[-500:])
        rows=list(ET.parse(Path(tmp,'tests.xml')).iter('testcase'))
        print(ver,'pytest exit',result.returncode,len(rows),'rows',flush=True)
        assert len(rows)==5 and {r.get('name') for r in rows}==set(cases),result.stdout[-1000:]
        for row in rows:
            assert row.find('skipped') is None and row.find('error') is None
            fail=row.find('failure')
            name=row.get('name')
            assert (fail is not None)==(name in cases[start:]), result.stdout[-1000:]
            reason=''
            if fail is not None:
                reason=fail.get('message').splitlines()[0]
                assert re.fullmatch(r'AssertionError: [0-9.]+ times the (CMap|content|content of all pages)',reason),reason
            print(' ',name,reason or 'PASS')
        assert result.returncode==int(start<5)
