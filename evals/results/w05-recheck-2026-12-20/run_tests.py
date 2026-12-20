"""Focused head and parent tests in scratch archives, no matrix."""
from pathlib import Path
import json,subprocess,shutil,os,time
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
SCRATCH=Path(json.loads((OUT/'locations.json').read_text())['scratch'])
if __name__=='__main__':
 for name,expected in [('head',0),('parent',1)]:
  d=SCRATCH/name
  if name=='parent':shutil.copyfile(SCRATCH/'head/backend/tests/test_load_harness.py',d/'backend/tests/test_load_harness.py')
  env={k:v for k,v in os.environ.items() if not k.startswith(('LANGSMITH_','LANGCHAIN_'))};env['DATA_DIR']=str(d/'review-data')
  t=time.monotonic();r=subprocess.run([str(ROOT/'.venv/bin/python'),'-m','pytest','backend/tests/test_load_harness.py','-q','-rA','-p','no:cacheprovider'],cwd=d,env=env,capture_output=True,text=True,timeout=90)
  (OUT/(name+'-tests.txt')).write_text(r.stdout+r.stderr+'\nexit='+str(r.returncode));assert r.returncode==expected
  print(name,r.returncode,time.monotonic()-t,r.stdout[-700:],flush=True)
