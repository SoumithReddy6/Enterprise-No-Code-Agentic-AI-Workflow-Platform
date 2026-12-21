"""Repeat the prior observations with assertions updated for the intended fixes; offline only."""
from pathlib import Path
import ast,contextlib,importlib.util,io,json,sys,threading,time,types
OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts.load.measure import cell_flags
if __name__=='__main__':
 base={'runs':40,'statuses':{'success':40},'reclaims':0,'double_successes':0,'timed_out':False,'model_calls':0,'model_calls_per_run':0,'item_requests':2000,'item_requests_per_run':50,'lock_lines':0,'poll_failures':0,'clock_gap_seconds':0}
 flags=[]
 for reclaims in [0,1,7]:
  for count in [0,1999,2000,2001,4000]:
   args={**base,'reclaims':reclaims,'item_requests':count};got=cell_flags(**args);bad=count<2000 or (reclaims==0 and count!=2000);assert ('item_request_mismatch' in got)==bad;flags.append({'reclaims':reclaims,'items':count,'flags':got})
 (OUT/'fixed-original-flag-cases.json').write_text(json.dumps(flags,indent=2))
 # Main-block replay retains the original probe's lightweight timing, now supplies sys.exit
 # and expects serial scheduling and nonzero failure outcomes.
 source=HEAD/'evals/results/w05-loop50-2026-12-14/mutants/mutants.py'
 spec=importlib.util.spec_from_file_location('w05_driver_observer',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 main=ast.parse(source.read_text()).body[-1];code=compile(ast.Module(body=[main],type_ignores=[]),str(source),'exec');rows=[]
 for case in ['all-good','failed-control','missed-planned-kill','one-planned-test-missed']:
  lock=threading.Lock();active=[0];peak=[0];dest=HEAD.parent/('observer-'+case);dest.mkdir(exist_ok=True)
  def fake(mid,repo,root):
   with lock:active[0]+=1;peak[0]=max(peak[0],active[0])
   time.sleep(.02)
   with lock:active[0]-=1
   bad=case=='failed-control' and mid=='M00';survives=case=='missed-planned-kill' and mid=='M01';partial=case=='one-planned-test-missed' and mid=='M01'
   planned=[] if mid=='M00' else ['test_a','test_b'];hit=[] if survives else (['test_a'] if partial else planned)
   failed=['control_test'] if bad else hit
   return {'id':mid,'killed':not bad if mid=='M00' else bool(failed),'planned':planned,'planned_hit':hit,'failed':failed,'ran':29}
  ns=dict(vars(module));ns.update(__name__='__main__',run=fake,sys=types.SimpleNamespace(argv=['mutants.py',str(HEAD),str(dest),'M00','M01','M02'],exit=sys.exit))
  captured=io.StringIO();status=0
  with contextlib.redirect_stdout(captured):
   try:exec(code,ns)
   except SystemExit as e:status=e.code
  assert peak[0]==1 and status==(0 if case=='all-good' else 1)
  rows.append({'case':case,'peak_oracles':peak[0],'exit':status,'printed':captured.getvalue().strip()})
 (OUT/'fixed-driver-observations.json').write_text(json.dumps(rows,indent=2))
 # Child exit/result consistency and no-test guards, all without actual pytest.
 child=[];original=module.subprocess.run
 for name,status,stdout,expected in [('pass',0,'PASSED test_a\n',False),('expected-kill',1,'FAILED test_a\n',False),('failed-exit-zero',0,'FAILED test_a\n',True),('passed-exit-one',1,'PASSED test_a\n',True),('collection-error',2,'ERROR test_a\n',True),('signal',-9,'PASSED test_a\n',True),('no-tests',0,'no tests ran\n',True)]:
  dest=HEAD.parent/('oracle-'+name);dest.mkdir(exist_ok=True)
  module.subprocess.run=lambda command,**kwargs:types.SimpleNamespace(returncode=status,stdout=stdout,stderr='')
  refused=False;message=None
  try:module.pytest(HEAD,dest,['unused'])
  except SystemExit as e:refused=True;message=str(e)
  finally:module.subprocess.run=original
  assert refused==expected;(child.append({'case':name,'refused':refused,'message':message}))
 (OUT/'child-exit-guards.json').write_text(json.dumps(child,indent=2))
 print('Original R1 cases now match policy; serial/control/planned-kill guards and seven child exit cases pass.')
