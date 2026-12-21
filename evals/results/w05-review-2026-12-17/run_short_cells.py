"""Two small authorized SQLite cells, no idle phase or full matrix; total guard 120 seconds."""
from pathlib import Path
import json,sys,time,statistics,os
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
os.environ['DATA_DIR']=str(HEAD/'short-cell-data')
from scripts.load.run import run_cell
if __name__=='__main__':
 baseline=json.loads((HEAD/'evals/results/load-baseline-2026-12-17/results.json').read_text());cells=[];started=time.monotonic()
 for name,n in [('w3',200),('loop50',40)]:
  if time.monotonic()-started>65:raise RuntimeError('Stop before the short-cell time budget is exceeded')
  row=run_cell('sqlite',None,1,name,0,n,1,OUT/'short-cells',45)
  assert row['statuses']=={'success':n} and row['completed']==n and row['flags']==[]
  rates=[x['runs_per_min'] for x in baseline['cells'] if x['database']=='sqlite' and x['workers']==1 and x['workflow']==name and x['latency_ms']==0]
  row['recorded_baseline_median']=statistics.median(rates);row['delta_from_recorded_median_percent']=round((row['runs_per_min']/row['recorded_baseline_median']-1)*100,1)
  cells.append(row);(OUT/'short-cell-results.json').write_text(json.dumps({'source_reviewed':'4643da5','seconds':time.monotonic()-started,'cells':cells,'not_claimed':'single cell measurements do not establish repeatability'},indent=2))
 print('short cell total seconds',time.monotonic()-started,flush=True)
