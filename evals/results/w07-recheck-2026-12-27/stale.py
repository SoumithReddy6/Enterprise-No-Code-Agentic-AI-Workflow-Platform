"""A worker loses the fence between starting a write and a clean stop."""
from damage import *
import asyncio,logging,signal
from backend.app.worker import Worker,serve_until_stopped
from backend.tests.test_platform_integration import write_flow
from backend.tests.test_claim_rules import worker_dies
lines=[]
class Log(logging.Handler):
    def emit(self,r):lines.append(json.loads(r.getMessage()))
logger=logging.getLogger('relay.journal')
logger.setLevel(logging.INFO);logger.addHandler(Log())
async def probe(s,kind):
    w=Worker(s,concurrency=1)
    conn=w.tools.save_connection(dict(name='Test',provider='http',endpoint='https://example.com'))
    i=s.create_run(write_flow(conn['id']).model_dump(),'{}')['id']
    pending=asyncio.Event()
    async def held(*args,**kw):
        pending.set()
        await asyncio.Event().wait()
    w.tools.execute=held
    active=asyncio.create_task(serve_until_stopped(w))
    await asyncio.wait_for(pending.wait(),6)
    worker_dies(s,i)
    lines.clear()
    os.kill(os.getpid(),signal.SIGTERM)
    await asyncio.wait_for(active,5)
    print(kind,'expired at shutdown, stored job',job(s,i)['status'],'marker',s.run(i)['write_nodes'],'journal',[(r['event'],r.get('status')) for r in lines])
for kind in ['sqlite','postgres']:
    with setup(kind) as s:asyncio.run(probe(s,kind))
