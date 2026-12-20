"""Exercise the supplied driver's main block with lightweight fake oracles, no heavy parallel jobs."""
import ast,importlib.util,json,threading,time,types
from pathlib import Path
OUT=Path(__file__).resolve().parent
SCRATCH=Path(json.loads((OUT/'locations.json').read_text())['scratch'])
SOURCE=SCRATCH/'head/evals/results/w05-loop50-2026-12-14/mutants/mutants.py'

if __name__=='__main__':
 spec=importlib.util.spec_from_file_location('driver',SOURCE);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 tree=ast.parse(SOURCE.read_text());main=tree.body[-1];assert isinstance(main,ast.If)
 code=compile(ast.Module(body=[main],type_ignores=[]),str(SOURCE),'exec')
 observations=[]
 for case in ['parallel-control','failed-control','missed-planned-kill']:
  lock=threading.Lock();active=[0];peak=[0];dest=SCRATCH/('driver-'+case);dest.mkdir(exist_ok=True)
  def oracle(mid,repo,root):
   with lock:active[0]+=1;peak[0]=max(peak[0],active[0])
   time.sleep(.03)
   with lock:active[0]-=1
   failed_control=case=='failed-control' and mid=='M00'
   survivor=case=='missed-planned-kill' and mid=='M01'
   return {'id':mid,'killed':not(failed_control or survivor),'planned':['planned_test'] if mid!='M00' else [],'planned_hit':[] if survivor else (['planned_test'] if mid!='M00' else []),'failed':['control_test'] if failed_control else ([] if survivor else (['planned_test'] if mid!='M00' else [])),'ran':26}
  ns=dict(vars(module));ns.update(__name__='__main__',run=oracle,sys=types.SimpleNamespace(argv=['mutants.py',str(SCRATCH),str(dest),'M00','M01','M02']))
  try:exec(code,ns);raised=None
  except BaseException as e:raised=repr(e)
  observations.append({'case':case,'peak_parallel_oracles':peak[0],'driver_exception':raised,'summary':json.loads((dest/'summary.json').read_text())})
 assert observations[0]['peak_parallel_oracles']==3
 assert observations[1]['driver_exception'] is None and observations[1]['summary']['M00']['control_passes'] is False
 assert observations[2]['driver_exception'] is None and observations[2]['summary']['M01']['killed'] is False
 (OUT/'driver-guard-probes.json').write_text(json.dumps(observations,indent=2));print(json.dumps(observations,indent=2))
