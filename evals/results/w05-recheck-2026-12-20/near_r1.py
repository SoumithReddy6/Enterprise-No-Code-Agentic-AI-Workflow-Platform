"""Bounded policy-boundary checks for R1, no processes or network."""
from pathlib import Path
import itertools,json,sys
OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts.load.measure import cell_flags
if __name__=='__main__':
 rows=[]
 for runs,items_per,reclaims,model_per,timed_out in itertools.product([0,1,40],[0,1,50],[0,1,7],[0,1],[False,True]):
  expected_items=runs*items_per;expected_models=runs*model_per
  counts=sorted({max(0,expected_items-1),expected_items,expected_items+1,expected_items+50})
  models=sorted({max(0,expected_models-1),expected_models,expected_models+1})
  for item_count,model_count in itertools.product(counts,models):
   statuses={'success':runs} if not timed_out else {'success':max(0,runs-1),'queued':1}
   args={'runs':runs,'statuses':statuses,'reclaims':reclaims,'double_successes':0,'timed_out':timed_out,'model_calls':model_count,'model_calls_per_run':model_per,'item_requests':item_count,'item_requests_per_run':items_per,'lock_lines':0,'poll_failures':0,'clock_gap_seconds':0}
   got=cell_flags(**args);expected=[]
   if timed_out:expected.append('timeout')
   if statuses.get('success',0)!=runs:expected.append('degraded')
   if not timed_out:
    if reclaims==0 and model_count!=expected_models:expected.append('model_call_mismatch')
    if item_count<expected_items or (reclaims==0 and item_count!=expected_items):expected.append('item_request_mismatch')
   assert got==expected,(args,got,expected)
   rows.append({'runs':runs,'items_per':items_per,'reclaims':reclaims,'model_per':model_per,'timed_out':timed_out,'items':item_count,'models':model_count,'flags':got})
 # The new check composes with other bad-cell flags and is not masked by sleep/cancellation.
 extras=[]
 clean={'runs':40,'statuses':{'success':40},'reclaims':1,'double_successes':0,'timed_out':False,'model_calls':0,'model_calls_per_run':0,'item_requests':1999,'item_requests_per_run':50,'lock_lines':0,'poll_failures':0,'clock_gap_seconds':0}
 for delta,flag in [({'clock_gap_seconds':600},'host_sleep'),({'clock_gap_seconds':None},'host_sleep'),({'lock_lines':1},'degraded'),({'poll_failures':1},'degraded'),({'double_successes':1},'double_success'),({'statuses':{'success':39,'cancelled':1}},'degraded')]:
  got=cell_flags(**{**clean,**delta});assert 'item_request_mismatch' in got and flag in got;extras.append({'change':delta,'flags':got})
 result={'boundary_cases':len(rows),'composition_cases':len(extras),'all_expected':True,'cases':rows,'composition':extras}
 (OUT/'near-r1-results.json').write_text(json.dumps(result,indent=2));print(len(rows),'boundary cases and',len(extras),'compositions match the documented fix.')
