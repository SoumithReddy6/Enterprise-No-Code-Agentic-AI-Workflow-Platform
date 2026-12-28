"""Call the real worker poll loop. Hold a bad expired approval ahead of healthy work."""
from damage import *
import asyncio,logging
from backend.app.worker import Worker
from backend.tests.test_worker_supervision import ECHO
from sqlalchemy.orm import Session
from backend.app.storage import RunRecord
async def probe(kind,case):
    with setup(kind) as s:
        i,a=waits_for_approval(s)
        j,b=waits_for_approval(s)
        target=s.create_run(ECHO,'hello')['id']
        if case=='account-utf8':spoil(s,i,case,sqlite[case])
        elif case=='array':spoil(s,i,case,b'[]')
        else:
            with Session(s.engine) as t:
                row=t.get(RunRecord,i)
                row.data={**row.data,case:['wrong']}
                t.commit()
        with s.engine.begin() as c:c.execute(text('update run_approvals set expires_at=0'))
        seen=[]
        real=s.claim_next
        def claim(*args):
            seen.append(1)
            return real(*args)
        s.claim_next=claim
        task=asyncio.create_task(Worker(s,concurrency=1).serve())
        for _ in range(24):
            await asyncio.sleep(.1)
            if job(s,target)['status']=='success':break
        task.cancel()
        await asyncio.wait_for(asyncio.gather(task,return_exceptions=True),5)
        print(kind,case,'expire_pending direct:',call(lambda:approvals.expire_pending(s)),'first',approval_status(s,a),'second',approval_status(s,b),'claim calls',len(seen),'healthy',job(s,target)['status'])
for kind in ('sqlite','postgres'):
    for case in ['array','loop_progress','checkpoints']+(['account-utf8'] if kind=='sqlite' else []):
        asyncio.run(probe(kind,case))
