import json, os, shutil, subprocess, time
from pathlib import Path

s=Path.cwd()
python=s/'venv/bin/python'
head=s/'head'
parent=s/'parent'
env=os.environ.copy()
for key in list(env):
    if key.startswith(('LANGSMITH_','LANGCHAIN_','RELAY_TEST_POSTGRES_URL','MILESTONE_POSTGRES_URL')):
        env.pop(key)
env.update(PYTHONDONTWRITEBYTECODE='1',DATA_DIR=str(s/'probe-data'),PYTHONHASHSEED='0')
req='backend/requirements.txt'
test='backend/tests/test_pip_audit_gate.py'
original=(head/req).read_text()
direct='test_backend_requirements_do_not_pin_orjson'
pins='test_langsmith_and_langgraph_sdk_pins_are_releases_without_orjson'
installed='test_installed_environment_has_no_orjson'
old_ls=original.replace('langsmith==0.16.11','langsmith==0.12.2')
old_sdk=original.replace('langgraph-sdk==0.4.16','langgraph-sdk==0.4.6')
old_both=old_ls.replace('langgraph-sdk==0.4.16','langgraph-sdk==0.4.6')
variants=[
 ('nonexact',original+'orjson>=3.12.0\n',[direct]),
 ('extras-marker',original+'ORJSON[example]>=3; python_version >= "3.10"\n',[direct]),
 ('old-langsmith-only',old_ls,[pins]),
 ('old-sdk-only',old_sdk,[pins]),
 ('old-upstreams-only',old_both,[pins]),
 ('original-M03',old_both.replace('meteorjson==3.13.0','orjson==3.12.0'),[direct,pins]),
]
result=[]
def run(label,root,testfile,expected,count):
    import xml.etree.ElementTree as ET
    xml=s/f'{label}.xml'
    p=subprocess.run([str(python),'-m','pytest',testfile,'-q','-p','no:cacheprovider',f'--junitxml={xml}'],
                     cwd=root,env=env,capture_output=True,text=True,timeout=45)
    (s/f'{label}.txt').write_text(p.stdout+p.stderr+f'\nexit {p.returncode}\n')
    cases=list(ET.parse(xml).iter('testcase'))
    fail=sorted(c.get('name') for c in cases if c.find('failure') is not None)
    bad=[c.get('name') for c in cases if c.find('error') is not None or c.find('skipped') is not None]
    assert len(cases)==count and len(set(c.get('name') for c in cases))==count
    assert not bad and fail==sorted(expected),(label,fail,bad)
    assert p.returncode==(1 if expected else 0),(label,p.returncode)
    row={'test':label,'cases':len(cases),'failed':fail,'exit':p.returncode}
    result.append(row)
    print(row,flush=True)
# Same vulnerable mutations on the old and new test files.
for label,text,expected in variants:
    d=s/('r2-'+label)
    shutil.copytree(head,d)
    (d/req).write_text(text)
    run('r2-'+label,d,test,expected,55)
    if label in ('nonexact','old-upstreams-only'):
        shutil.copyfile(parent/test,d/test)
        run('parent-'+label,d,test,[],53)
# Use the old M03's actual replacement: meteorjson removed, orjson added.
# In addition, both absence assertions fail independently in the new driver M07/M08.
(s/'r2-summary.json').write_text(json.dumps(result,indent=2)+'\n')
