"""Benign workflow instrumentation; no exploit payloads, API keys or network."""
import asyncio
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import traceback

OUT = Path(__file__).resolve().parent
HEAD = Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
for key in list(os.environ):
    if key.startswith(('LANGSMITH_', 'LANGCHAIN_')):
        os.environ.pop(key)
os.environ['DATA_DIR']=str(HEAD/'reachability-data')
# Refuse attempted socket connections during the offline workflow probe.
def audit(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):
        raise RuntimeError('Network disabled in reachability probe')
sys.addaudithook(audit)
import orjson
calls=[]
for name in ('loads','dumps'):
    original=getattr(orjson,name)
    def wrapper(*args,_original=original,_name=name,**kwargs):
        calls.append({'function':_name,'stack':traceback.format_stack(limit=12)})
        return _original(*args,**kwargs)
    setattr(orjson,name,wrapper)

async def run():
    from backend.app.models import Workflow
    from backend.app.compiler import compile_workflow
    from langsmith.utils import tracing_is_enabled
    raw={'version':1,'name':'Reviewer greeting','nodes':[
        {'id':'input','type':'chat_input'},
        {'id':'prompt','type':'prompt','config':{'template':'Hello {message}'},'inputs':{'message':'input.message'}},
        {'id':'out','type':'response','inputs':{'text':'prompt.text'}}],
        'edges':[{'id':'a','source':'input','target':'prompt'},{'id':'b','source':'prompt','target':'out'}]}
    enabled=tracing_is_enabled()
    result=await compile_workflow(Workflow.model_validate(raw),lambda _:'',message='Reviewer').graph.ainvoke({'values':{}})
    assert result['values']['out']['text']=='Hello Reviewer'
    record={'tracing_enabled':enabled,'imported':{m:m in sys.modules for m in ['orjson','langgraph_sdk','langsmith']},'orjson_calls':calls,'versions':{m:importlib.metadata.version(m) for m in ['orjson','langsmith','langgraph','langgraph-sdk']}}
    (OUT/'reachability.json').write_text(json.dumps(record,indent=2))
    print(json.dumps({**record,'orjson_calls':len(calls)},indent=2))
    from langsmith import tracing_context
    with tracing_context(enabled=True):
        assert tracing_is_enabled() is True
    print('Explicit tracing context enables tracing without any tracing environment variable (Relay does not configure this).')

if __name__=='__main__':asyncio.run(run())
