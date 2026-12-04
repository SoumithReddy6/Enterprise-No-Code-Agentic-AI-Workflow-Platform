import importlib.util,json,os,subprocess,sys,time
from pathlib import Path
out=Path(__file__).resolve().parent
scratch=Path((out/'scratch-path.txt').read_text().strip())
repo=Path.cwd()
py=str(repo/'.venv/bin/python')
spec=importlib.util.spec_from_file_location('definitions',scratch/'head/evals/results/a61-part3-2026-11-16/mutants/mutants.py')
defs=importlib.util.module_from_spec(spec);spec.loader.exec_module(defs)
child="""import json,sys,tempfile,time
from pathlib import Path
from scripts.check_production_scenarios import Lab
from scripts.scenarios.repeat_loops import TOKEN_LIMIT,LoopModels,models_for_lab,repeat_scenarios
out=Path(sys.argv[1]);wanted=json.loads(sys.argv[2]);out.mkdir(parents=True,exist_ok=True);rows=[]
with tempfile.TemporaryDirectory(prefix='relay-review-lab-') as temp:
 models=LoopModels();lab=Lab(temp,out);lab.env['OLLAMA_BASE_URL']=models.url;lab.env['RELAY_RUN_TOKEN_LIMIT']=str(TOKEN_LIMIT)
 try:
  lab.boot()
  for model in models_for_lab():
   response=lab.client.post('/api/models',json={'provider':'ollama','model':model});assert response.status_code==201,response.text
  for id,phase,name,fn in repeat_scenarios(lab,models):
   if wanted and id not in wanted:continue
   start=time.monotonic()
   try: details=fn();row={'id':id,'status':'passed','details':details}
   except Exception as exc:row={'id':id,'status':'failed','error':repr(exc)}
   row['seconds']=time.monotonic()-start;rows.append(row)
  histories=[lab.client.get('/api/runs/'+item['id']).json() for item in lab.client.get('/api/runs').json()]
  (out/'runs.json').write_text(json.dumps(histories,indent=2));(out/'receiver.json').write_text(json.dumps(lab.provider.calls,indent=2))
 finally:lab.close();models.close()
(out/'rows.json').write_text(json.dumps(rows,indent=2))
print(json.dumps(rows),flush=True)
"""
summary={}
for mid in sys.argv[1:]:
 copy=scratch/('lab-'+mid);copy.mkdir()
 rev='b1c2bb5' if mid=='PARENT' else '24e659c'
 a=subprocess.Popen(['git','archive',rev],cwd=repo,stdout=subprocess.PIPE);subprocess.run(['tar','-x','-C',str(copy)],stdin=a.stdout,check=True);assert a.wait()==0
 if mid=='PARENT':
  import shutil
  shutil.copy2(scratch/'head/scripts/scenarios/repeat_loops.py',copy/'scripts/scenarios/repeat_loops.py');wanted=[]
 else:
  path,old,new,_,planned=defs.MUTANTS[mid];wanted=[x for x in planned if x.startswith('S')]
  if path:
   f=copy/path;t=f.read_text();assert t.count(old)==1;f.write_text(t.replace(old,new))
 for cmd in [['git','init','-q'],['git','add','-f','backend','scripts'],['git','-c','user.name=Review Scratch','-c','user.email=review@example.invalid','commit','-qm',mid+' review scratch']]:subprocess.run(cmd,cwd=copy,check=True,stdout=subprocess.DEVNULL)
 dest=out/'lab-probes'/mid;dest.mkdir(parents=True,exist_ok=True)
 r=subprocess.run([py,'-u','-c',child,str(dest),json.dumps(wanted)],cwd=copy,env={**os.environ,'DATA_DIR':str(scratch/('lab-data-'+mid))},capture_output=True,text=True,timeout=100)
 (dest/'console.txt').write_text(r.stdout+r.stderr);assert r.returncode==0,(mid,r.stderr)
 rows=json.loads((dest/'rows.json').read_text());assert rows
 expected=wanted or ['S25','S26a','S26b','S26c','S27','S28','S29'];assert set(expected)=={x['id'] for x in rows}
 if mid=='M00':assert all(x['status']=='passed' for x in rows)
 elif mid=='PARENT':assert [x['id'] for x in rows if x['status']!='passed']==['S26b']
 else:assert all(x['status']=='failed' for x in rows),rows
 summary[mid]=rows;(out/('lab-summary-'+sys.argv[1]+'.json')).write_text(json.dumps(summary,indent=2));print(mid,[(x['id'],x['status']) for x in rows],flush=True)
