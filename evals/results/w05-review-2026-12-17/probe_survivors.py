"""Bounded offline run_cell wiring probes: distinguish M13/M17 without sockets or sleeping."""
from pathlib import Path
import importlib.util,json,sys,tempfile
OUT=Path(__file__).resolve().parent
SCRATCH=Path(json.loads((OUT/'locations.json').read_text())['scratch'])
HEAD=SCRATCH/'head'
sys.path.insert(0,str(HEAD))

class Clock:
 def __init__(self,gap):self.gap=gap;self.wall_calls=0;self.ticks=0
 def time(self):self.wall_calls+=1;return 1000+(self.gap if self.wall_calls>1 else 0)
 def monotonic(self):self.ticks+=1;return self.ticks*.001
 def sleep(self,n):pass


def probe(mid,gap):
 source=(HEAD/'scripts/load/run.py').read_text()
 if mid=='M13':
  old='            model_calls, item_requests = stub.calls, receiver.items';assert source.count(old)==1
  source=source.replace(old,'            model_calls, item_requests = 10, receiver.items')
 elif mid=='M17':
  old='            clock_gap = round((time.time() - wall_start) - (time.monotonic() - monotonic_start), 2)';assert source.count(old)==1
  source=source.replace(old,'            clock_gap = 0.0')
 folder=SCRATCH/('wiring-'+mid+str(gap));folder.mkdir(exist_ok=True);p=folder/'run.py';p.write_text(source)
 spec=importlib.util.spec_from_file_location('scripts.load.reviewer_'+mid+str(gap),p);r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
 state={}
 class Stub:
  url='http://unused.invalid'
  def __init__(self,*a):state['stub']=self;self.calls=0
  def reset(self):self.calls=0
  def close(self):pass
 class Receiver:
  port=0
  def __init__(self,*a):self.items=0
  def reset(self):self.items=0
  def close(self):pass
 class Stack:
  connections={}
  def __init__(self,*a):pass
  def start_api(self,*a):pass
  def submit(self,workflow,n):state['runs']=n
  def start_workers(self,n):state['stub'].calls=state['runs']
  def worker_log_counts(self):return {'database is locked':0,'poll_failure':0}
  def close(self):pass
 class Reader:
  queries=0
  def __init__(self,*a):pass
  def reset_statements(self):pass
  def counters(self):return None
  def statuses(self):return {'success':state['runs']}
  def statements(self):return None
  def timings(self):return {str(i):{'created':'2026-12-17T00:00:00+00:00','status':'success','finished':'2026-12-17T00:00:03+00:00','error':'','claims':['2026-12-17T00:00:02+00:00'],'successes':1} for i in range(state['runs'])}
  def close(self):pass
 r.ModelStub=Stub;r.Receiver=Receiver;r.Stack=Stack;r.Reader=Reader;r.time=Clock(gap)
 c=r.run_cell('sqlite',None,1,'w3',0,3,1,folder,10)
 return {'variant':mid,'injected_wall_gap':gap,'runs':c['runs'],'observed_stub_calls':state['stub'].calls,'reported_model_calls':c['model_calls'],'reported_clock_gap':c['clock_gap_seconds'],'flags':c['flags']}

if __name__=='__main__':
 rows=[probe('M00',0),probe('M13',0),probe('M00',600),probe('M17',600)]
 assert rows[0]['reported_model_calls']==3 and rows[0]['flags']==[]
 assert rows[1]['reported_model_calls']==10 and 'model_call_mismatch' in rows[1]['flags']
 assert 'host_sleep' in rows[2]['flags'] and rows[2]['reported_clock_gap']>599
 assert rows[3]['reported_clock_gap']==0 and 'host_sleep' not in rows[3]['flags']
 (OUT/'survivor-counterexamples.json').write_text(json.dumps(rows,indent=2));print(json.dumps(rows,indent=2))
