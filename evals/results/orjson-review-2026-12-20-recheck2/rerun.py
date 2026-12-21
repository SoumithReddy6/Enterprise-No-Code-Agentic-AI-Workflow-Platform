from pathlib import Path
import os,subprocess,json,time
s=Path.cwd()
e=s/'head/evals/results/orjson-review-2026-12-20/mutants'
py=s/'venv/bin/python'
env={k:v for k,v in os.environ.items() if not k.startswith(('LANGSMITH_','LANGCHAIN_','PYTHONPATH','RELAY_TEST_POSTGRES','MILESTONE_POSTGRES'))}
env.update(DATA_DIR=str(s/'data'),PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0',
           REAL_PYTHON=str(py),PROBE_PLUGIN_DIR=str(e/'adverse'))
runs=[('identity',s/'identity_wrapper.py'),('parent-identity',s/'identity_wrapper.py'),('normal',py)]
runs.extend((name,s/'adverse.py') for name in ['same-leaf-M04','skip-M00','exit1-M04','exit0-M05','deselect-M02'])
runs.append(('extended',s/'extended_wrapper.py'))
runs.append(('more',s/'more.py'))
for label,child in runs:
    source=s/('head' if label=='normal' else 'tests')
    work=s/label
    driver=s/'parent.py' if label=='parent-identity' else e/'mutants.py'
    assert not work.exists()
    start=time.monotonic()
    p=subprocess.run([str(py),str(driver),str(source),str(work),str(child),str(s/'four.json')],
                     cwd=s,env=dict(env,PROBE_FAULT=label),timeout=110,text=True,capture_output=True)
    (work/'output.txt').write_text(p.stdout+p.stderr+f'\ndriver exit {p.returncode}\n')
    info=json.loads((work/'summary.json').read_text())
    print(label,'exit',p.returncode,'invalid',info['invalid'],'fatal',info['fatal'],'seconds',round(time.monotonic()-start,1),flush=True)
