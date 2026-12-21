import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

s=Path.cwd()
head, parent=s/'head',s/'parent'
python=s/'venv/bin/python'
env=os.environ.copy()
for key in list(env):
    if key.startswith(('LANGSMITH_','LANGCHAIN_','RELAY_TEST_POSTGRES_URL','MILESTONE_POSTGRES_URL')):
        env.pop(key)
env.update(PYTHONDONTWRITEBYTECODE='1',DATA_DIR=str(s/'probe-data'),PYTHONHASHSEED='0')
evidence=s/'probe-output'
evidence.mkdir(exist_ok=True)
testpath='backend/tests/test_pip_audit_gate.py'
new_test='test_backend_requirements_do_not_pin_orjson'
live_test='test_live_exceptions_file_holds_no_exception'
old_exceptions=(parent/'backend/audit-exceptions.json').read_bytes()
old_requirements=(parent/'backend/requirements.txt').read_bytes()

def run(label, root, expected, selection=None, count=53):
    xml=evidence/f'{label}.xml'
    p=subprocess.run([str(python),'-m','pytest','-q',testpath if not selection else testpath+selection,
                      f'--junitxml={xml}'],cwd=root,env=env,capture_output=True,text=True,timeout=45)
    (evidence/f'{label}.txt').write_text(p.stdout+p.stderr+f'\nexit {p.returncode}\n')
    cases=list(ET.parse(xml).iter('testcase'))
    names=[c.attrib['name'] for c in cases]
    assert len(names)==len(set(names))==count,(label,names)
    failed=sorted(c.attrib['name'] for c in cases if c.find('failure') is not None)
    skipped=[c.attrib['name'] for c in cases if c.find('skipped') is not None or c.find('error') is not None]
    assert not skipped,(label,skipped)
    assert failed==sorted(expected),(label,failed,expected)
    assert p.returncode==(1 if expected else 0),(label,p.returncode)
    row={'id':label,'ran':len(cases),'failed':failed,'skip_or_errors':skipped,'exit':p.returncode}
    print(label,row,flush=True)
    return row

# Red with new tests only and the actual parent files.
red=s/'red-parent'; shutil.copytree(parent,red)
shutil.copyfile(head/testpath,red/testpath)
rows=[run('red-parent',red,[new_test,live_test])]
variants={
 'M00':None,
 'M01':('backend/requirements.txt',(head/'backend/requirements.txt').read_text().replace('meteorjson==3.13.0\n','meteorjson==3.13.0\norjson==3.12.0\n').encode()),
 'M02':('backend/audit-exceptions.json',old_exceptions),
 'M03':('backend/requirements.txt',old_requirements),
 'M04':('backend/requirements.txt',(head/'backend/requirements.txt').read_bytes()+b'# orjson==3.12.0 (removed)\n'),
 'R-extra-nonexact':('backend/requirements.txt',(head/'backend/requirements.txt').read_bytes()+b'orjson>=3.12.0\n'),
 'R-extra-transitive':('backend/requirements.txt',(head/'backend/requirements.txt').read_text().replace('langgraph-sdk==0.4.16','langgraph-sdk==0.4.6').replace('langsmith==0.16.11','langsmith==0.12.2').encode())
}
for label, mutation in variants.items():
    root=s/label
    shutil.copytree(head,root)
    if mutation:
        path,content=mutation
        assert (root/path).read_bytes()!=content
        (root/path).write_bytes(content)
    subprocess.run(['git','init','-q'],cwd=root,check=True)
    # Commit only the probe inputs so that each throwaway repo has a stable mutant baseline.
    subprocess.run(['git','add','backend/requirements.txt','backend/audit-exceptions.json',testpath],cwd=root,check=True)
    subprocess.run(['git','-c','user.name=review-probe','-c','user.email=review-probe@example.invalid','commit','-qm',label],cwd=root,check=True)
    expected=[new_test] if label in ('M01','M03') else [live_test] if label=='M02' else []
    rows.append(run(label,root,expected))
(evidence/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
