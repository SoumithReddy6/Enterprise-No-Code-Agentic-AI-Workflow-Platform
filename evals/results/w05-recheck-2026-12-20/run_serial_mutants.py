"""Invoke the fixed serial entrypoint against an archived throwaway repository; no full matrix."""
from pathlib import Path
import json,subprocess,os,signal,time
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
if __name__=='__main__':
 env={k:v for k,v in os.environ.items() if not k.startswith(('LANGSMITH_','LANGCHAIN_'))}
 env.update({'GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'commit.gpgsign','GIT_CONFIG_VALUE_0':'false','DATA_DIR':str(HEAD/'review-mutant-data')})
 if not (HEAD/'.git').exists():
  for cmd in [['git','init','-q'],['git','add','-A'],['git','-c','user.name=Review','-c','user.email=review@example.invalid','commit','-qm','Archived b0b5a55 reviewer control']]:subprocess.run(cmd,cwd=HEAD,env=env,check=True)
 target=OUT/'mutants';target.mkdir(exist_ok=True)
 command=[str(ROOT/'.venv/bin/python'),str(HEAD/'evals/results/w05-loop50-2026-12-14/mutants/mutants.py'),str(HEAD),str(target)]
 started=time.monotonic();timed_out=False
 with (OUT/'mutants-console.txt').open('w') as log:
  proc=subprocess.Popen(command,cwd=HEAD,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  try:status=proc.wait(timeout=270)
  except subprocess.TimeoutExpired:
   timed_out=True;os.killpg(proc.pid,signal.SIGTERM)
   try:status=proc.wait(timeout=10)
   except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);status=proc.wait(timeout=5)
 row={'command':command,'exit':status,'timed_out':timed_out,'seconds':time.monotonic()-started}
 (OUT/'mutants-run.json').write_text(json.dumps(row,indent=2));print(row,flush=True)
 if not timed_out:
  d=json.loads((target/'summary.json').read_text());assert len(d)==23 and d['M00']['control_passes']
  assert all(v['ran']==29 and (v.get('killed',v.get('control_passes'))) and set(v['planned'])==set(v['planned_hit']) for v in d.values())
  assert status==0;print('22 of 22 killed, M00 passes; every planned test failed; 29 cases per oracle.',flush=True)
