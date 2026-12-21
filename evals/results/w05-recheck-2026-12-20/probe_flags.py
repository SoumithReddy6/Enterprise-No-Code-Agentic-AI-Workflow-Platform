"""Reproduce an unflagged receiver count breach after a re-claim; no processes or network."""
from pathlib import Path
import json,sys
OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts.load.measure import cell_flags
if __name__=='__main__':
 base={'runs':40,'statuses':{'success':40},'reclaims':0,'double_successes':0,'timed_out':False,'model_calls':0,'model_calls_per_run':0,'item_requests':1999,'item_requests_per_run':50,'lock_lines':0,'poll_failures':0,'clock_gap_seconds':0}
 rows=[]
 for reclaims in [0,1]:
  for calls in [1999,2000,2001]:
   inputs={**base,'reclaims':reclaims,'item_requests':calls};rows.append({'inputs':inputs,'flags':cell_flags(**inputs)})
 assert rows[0]['flags']==['item_request_mismatch'] and rows[3]['flags']==[]
 (OUT/'reclaimed-item-count-probe.json').write_text(json.dumps(rows,indent=2));print([(x['inputs']['reclaims'],x['inputs']['item_requests'],x['flags']) for x in rows])
