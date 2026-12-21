"""Rerun supplied W05 mutants one at a time, including real H08 cells. No parallel heavy jobs."""
from pathlib import Path
import importlib.util,json,subprocess,os,time,sys
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
SCRATCH=Path(json.loads((OUT/'locations.json').read_text())['scratch'])
HEAD=SCRATCH/'head'
if __name__=='__main__':
 os.environ.update({'GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'commit.gpgsign','GIT_CONFIG_VALUE_0':'false'})
 if not (HEAD/'.git').exists():
  for cmd in [['git','init','-q'],['git','add','-A'],['git','-c','user.name=Review','-c','user.email=review@example.invalid','commit','-qm','Archived 4643da5 reviewer control']]:subprocess.run(cmd,cwd=HEAD,check=True)
 source=HEAD/'evals/results/w05-loop50-2026-12-14/mutants/mutants.py'
 spec=importlib.util.spec_from_file_location('w05_mutants',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 target=OUT/'mutants';target.mkdir(exist_ok=True)
 original_run=subprocess.run;child_exits=[]
 def tracked_run(command,*args,**kwargs):
  result=original_run(command,*args,**kwargs)
  if isinstance(command,list) and 'pytest' in command:
   child_exits.append(result.returncode)
  return result
 subprocess.run=tracked_run
 rows=json.loads((target/'verified-summary.json').read_text()) if (target/'verified-summary.json').exists() else {};started=time.monotonic()
 try:
  for mid in (sys.argv[1:] or list(module.MUTANTS)):
   if mid in rows:continue
   if time.monotonic()-started>220:raise RuntimeError('Review runtime budget reached; stop before a five-minute run')
   count=len(child_exits);row=module.run(mid,HEAD,target);assert len(child_exits)==count+1
   expected=0 if not row['failed'] else 1
   assert child_exits[-1]==expected and row['ran']==26
   assert set(row['planned'])==set(row['planned_hit'])
   if mid in ('M13','M17'):assert not row['killed']
   else:assert row['killed']
   rows[mid]={**row,'pytest_exit':child_exits[-1]};(target/'verified-summary.json').write_text(json.dumps(rows,indent=2))
 finally:subprocess.run=original_run
 print('entries',len(rows),'actual kills',sum(v['killed'] for k,v in rows.items() if k!='M00'),'seconds',time.monotonic()-started,flush=True)
