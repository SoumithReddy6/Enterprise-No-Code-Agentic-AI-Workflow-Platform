"""Validate the saved W05 matrix and regenerate reports only in the scratch archive."""
import collections,copy,difflib,json,statistics,subprocess,sys
from pathlib import Path
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts.load import measure,report,run,workflows
if __name__=='__main__':
 folder=HEAD/'evals/results/load-baseline-2026-12-17'
 r=json.loads((folder/'results.json').read_text());cs=r['cells'];bad=[]
 expected=run.matrix(['sqlite','postgres'],[1,4,16,32],['w3','w20','loop50'],[0,200],3)
 key=lambda c:(c['database'],c['workers'],c['workflow'],c['latency_ms'],c['repeat'])
 assert collections.Counter(map(key,cs))==collections.Counter(map(key,expected))
 for c in cs:
  spec=workflows.WORKFLOWS[c['workflow']]
  assert c['runs']==spec.runs and c['completed']==c['runs'] and c['statuses']=={'success':c['runs']}
  assert c['double_successes']==0 and c['success_events']==c['runs']
  assert c['runs_per_min']==round(c['completed']/c['drain_seconds']*60,1)
  logs=c['worker_log_lines']
  flags=measure.cell_flags(runs=c['runs'],statuses=c['statuses'],reclaims=c['reclaims'],double_successes=c['double_successes'],timed_out=False,model_calls=c['model_calls'],model_calls_per_run=spec.model_calls,item_requests=c['item_requests'],item_requests_per_run=spec.item_requests,lock_lines=logs['database is locked'],poll_failures=logs['poll_failure'],clock_gap_seconds=c['clock_gap_seconds'])
  if flags!=c['flags']:bad.append({'cell':key(c),'expected_flags':flags,'flags':c['flags']})
 assert not bad
 groups={}
 for c in cs:
  if 'host_sleep' not in c['flags']:groups.setdefault(key(c)[:-1],[]).append(c)
 medians=[{'database':k[0],'workers':k[1],'workflow':k[2],'latency_ms':k[3],'rates':[c['runs_per_min'] for c in v],'median':statistics.median(c['runs_per_min'] for c in v),'noisy':(max(c['runs_per_min'] for c in v)-min(c['runs_per_min'] for c in v))/statistics.median(c['runs_per_min'] for c in v)>.15} for k,v in sorted(groups.items())]
 regenerated=[]
 for name in ['', 'rerun-host-sleep','idle-rollbacks']:
  d=folder/name;old=(d/'summary.md').read_text();report.write_summary(d);new=(d/'summary.md').read_text();diff=''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True)))
  (OUT/('summary-diff-'+(name or 'matrix')+'.txt')).write_text(diff);regenerated.append({'report':name or 'matrix','byte_equal':old==new})
 artifact={'cells':len(cs),'runs':sum(c['runs'] for c in cs),'completed':sum(c['completed'] for c in cs),'awake_cells':sum('host_sleep' not in c['flags'] for c in cs),'all_flags_recompute':not bad,'summary_regeneration':regenerated,'groups':medians}
 (OUT/'artifact-checks.json').write_text(json.dumps(artifact,indent=2))
 print(json.dumps({k:v for k,v in artifact.items() if k!='groups'},indent=2))
 # Count actual non-control kills, not a passing M00.
 m=json.loads((HEAD/'evals/results/w05-loop50-2026-12-14/mutants/summary.json').read_text());summary={'entries_including_control':len(m),'mutants_excluding_control':len(m)-1,'killed':sum(v.get('killed',False) for v in m.values()),'survivors':[k for k,v in m.items() if k!='M00' and not v['killed']],'control_passes':m['M00']['control_passes']}
 (OUT/'recorded-mutant-counts.json').write_text(json.dumps(summary,indent=2));print(summary)
 for args,name in [(['-m','scripts.check_readme_claims'],'readme'),(['-m','pytest','backend/tests','--collect-only','-q'],'collection')]:
  t=subprocess.run([str(ROOT/'.venv/bin/python'),*args],cwd=HEAD,capture_output=True,text=True,timeout=60);(OUT/(name+'.txt')).write_text(t.stdout+t.stderr+'\nexit='+str(t.returncode));assert t.returncode==0;print(name,t.stdout[-150:])
