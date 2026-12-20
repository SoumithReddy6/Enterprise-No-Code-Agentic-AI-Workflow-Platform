"""Replay unchanged prior probes; some assertions intentionally describe the old defects."""
from pathlib import Path
import json,subprocess,sys
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
if __name__=='__main__':
 rows=[]
 for name in ['probe_flags.py','probe_mutant_driver.py','probe_survivors.py']:
  r=subprocess.run([str(ROOT/'.venv/bin/python'),str(OUT/name)],cwd=HEAD,capture_output=True,text=True,timeout=30)
  (OUT/('raw-'+name[:-3]+'.txt')).write_text(r.stdout+r.stderr+'\nexit='+str(r.returncode));rows.append({'probe':name,'exit':r.returncode});print(name,r.returncode,(r.stdout+r.stderr)[-450:])
 (OUT/'raw-probe-outcomes.json').write_text(json.dumps(rows,indent=2))
