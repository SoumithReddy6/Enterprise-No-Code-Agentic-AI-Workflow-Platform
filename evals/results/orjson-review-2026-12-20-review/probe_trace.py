import asyncio
import importlib.metadata as md
import importlib.util
import json
import os
import socket
import sys
from pathlib import Path
from unittest.mock import patch

# No user credentials, LangSmith profile, trace endpoint, or real transport.
def no_connection(*args, **kwargs):
    raise AssertionError('Probe must not make a network connection')

import requests
from langgraph.graph import StateGraph
from langsmith import Client, utils
from langsmith._internal import _orjson
from langchain_core.tracers import langchain
from backend.app.compiler import compile_workflow
from backend.app.models import Workflow

print('packages', {p:md.version(p) for p in ('langgraph','langchain-core','langsmith','langgraph-sdk')})
for name in ('orjson','meteorjson','langsmith','langgraph_sdk'):
    found=importlib.util.find_spec(name) is not None
    print('module',name,'installed',found,'loaded',name in sys.modules)
if md.version('langsmith')=='0.16.11':
    assert importlib.util.find_spec('orjson') is None and 'orjson' not in sys.modules
    assert 'meteorjson' in sys.modules
    assert not any(d.metadata['Name'].lower()=='orjson' for d in md.distributions())

def reply(method,url,**kwargs):
    body=kwargs.get('data')
    payload=None
    if isinstance(body,(bytes,str)):
        payload=json.loads(body)
    sends.append((method.upper(),url.split('/')[-1],payload))
    r=requests.Response()
    r.status_code=200
    r._content=b'{}'
    r.url=url
    return r

wf=Workflow.model_validate({'version':1,'contract':1,'name':'Review','nodes':[
    {'id':'input','type':'chat_input'},
    {'id':'p','type':'prompt','inputs':{'message':'input.message'},'config':{'template':'{message}'}},
    {'id':'out','type':'response','inputs':{'text':'p.text'}}],
    'edges':[{'id':'a','source':'input','target':'p'},{'id':'b','source':'p','target':'out'}]})
async def execute():
    result=await compile_workflow(wf,message='review-synthetic-marker').graph.ainvoke({'values':{}})
    return result['values']['out']

cases=[
 ('off',{},False),
 ('langsmith-v2',{'LANGSMITH_TRACING_V2':'true'},True),
 ('langsmith-legacy',{'LANGSMITH_TRACING':'true'},True),
 ('langchain-v2',{'LANGCHAIN_TRACING_V2':'true'},True),
 ('langchain-legacy',{'LANGCHAIN_TRACING':'true'},True),
 ('false-v2-true-legacy',{'LANGSMITH_TRACING_V2':'false','LANGSMITH_TRACING':'true'},False),
 ('conflict',{'LANGSMITH_TRACING_V2':'false','LANGCHAIN_TRACING_V2':'true'},False)
]
for label,env,expected in cases:
    for key in list(os.environ):
        if key.startswith(('LANGSMITH_','LANGCHAIN_','OTEL_')):
            os.environ.pop(key)
    os.environ.update(env)
    utils.get_env_var.cache_clear()
    utils.get_tracer_project.cache_clear()
    sends=[]
    serializer_calls=[]
    original_dumps=_orjson.dumps
    def count_dumps(*args,**kwargs):
        serializer_calls.append(1)
        return original_dumps(*args,**kwargs)
    session=requests.Session()
    with patch.object(session,'request',side_effect=reply), patch.object(requests.Session,'request',side_effect=no_connection), patch.object(socket.socket,'connect',side_effect=no_connection), patch.object(_orjson,'dumps',side_effect=count_dumps):
        client=Client(api_url='http://localhost:1',session=session,auto_batch_tracing=False)
        with patch.object(langchain,'get_client',return_value=client):
            enabled=utils.tracing_is_enabled()
            assert enabled==expected,(label,enabled,expected)
            result=asyncio.run(execute())
            langchain.wait_for_all_tracers()
    client.close()
    creates=sum(method=='POST' for method,_,_ in sends)
    patches=sum(method=='PATCH' for method,_,_ in sends)
    marker=sum('review-synthetic-marker' in str(payload) for _,_,payload in sends)
    print(label,'enabled',enabled,'response',result,'POST',creates,'PATCH',patches,'JSON dumps',len(serializer_calls),'synthetic marker in payloads',marker,flush=True)
    assert 'review-synthetic-marker' in str(result)
    assert bool(creates)==expected,(label,sends)
    assert bool(patches)==expected,(label,sends)
    assert bool(serializer_calls)==expected,(label,len(serializer_calls))
    assert bool(marker)==expected,(label,marker)
