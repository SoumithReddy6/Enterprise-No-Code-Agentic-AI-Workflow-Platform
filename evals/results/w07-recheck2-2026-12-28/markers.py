"""Interrupt after write intent. Alter only representation around that stored intent."""
from damage import *
import asyncio
from backend.app.worker import Worker
from backend.tests.test_platform_integration import write_flow
from backend.tests.test_claim_rules import worker_dies
async def probe(s,kind,label):
    w=Worker(s,concurrency=1)
    calls=[]
    async def send(*args,**kw):
        calls.append(1)
        if len(calls)==1:raise ValueError('uncertain first send')
        return 'unexpected replay'
    w.tools.execute=send
    conn=w.tools.save_connection(dict(name='Test',provider='http',endpoint='https://example.com'))
    i=s.create_run(write_flow(conn['id']).model_dump(),'{}')['id']
    await w.execute(s.claim_next(w.owner))
    assert calls==[1] and s.run(i)['write_nodes']==['tool']
    raw=stored(s,i)
    change={'array':b'['+raw+b']','quoted':json.dumps(raw.decode()).encode(),'partial':raw[:-1],'nan':raw[:-1]+b',"bad":NaN}','utf8':raw[:-1]+b',"bad":"\xff"}','comma':raw[:-1]+b',}'}[label]
    spoil(s,i,label,change)
    with api(s) as c:res=c.post('/api/runs/'+i+'/resume')
    direct=call(lambda:s.resume_run(i))
    assert not isinstance(direct,dict)
    # Independently model an expired lease awaiting recovery.
    with s.engine.begin() as c:c.execute(text("update execution_jobs set status='running',lease_until=0 where run_id=:i"),dict(i=i))
    taken=call(lambda:s.claim_next(w.owner))
    if isinstance(taken,dict):await w.execute(taken)
    print(kind,label,'resume HTTP',res.status_code,'direct',direct,'worker received job',isinstance(taken,dict),'unchanged',stored(s,i)==change,'sends total',len(calls))
    assert calls==[1]
for kind in ['sqlite','postgres']:
    for label in ['array','quoted']+(['partial','nan','utf8','comma'] if kind=='sqlite' else []):
        with setup(kind) as s:asyncio.run(probe(s,kind,label))
