"""Focused archived W05 tests; no external service or original-tree execution."""
from pathlib import Path
import json,subprocess,shutil,time,os
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
SCRATCH=Path(json.loads((OUT/'locations.json').read_text())['scratch'])
PYTHON=str(ROOT/'.venv/bin/python')
if __name__=='__main__':
 for name in ['head','parent']:
  d=SCRATCH/name
  if name=='parent':shutil.copyfile(SCRATCH/'head/backend/tests/test_load_harness.py',d/'backend/tests/test_load_harness.py')
  cmd=[PYTHON,'-m','pytest','backend/tests/test_load_harness.py','-q','-rA','-p','no:cacheprovider']
  t=time.monotonic();r=subprocess.run(cmd,cwd=d,capture_output=True,text=True,timeout=90,env={**os.environ,'DATA_DIR':str(d/'review-data')})
  (OUT/(name+'-tests.txt')).write_text(r.stdout+r.stderr+'\nexit='+str(r.returncode));print(name,r.returncode,time.monotonic()-t,r.stdout[-900:],flush=True)
