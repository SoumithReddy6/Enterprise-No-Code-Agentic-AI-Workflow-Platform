"""Real supervisor, minimum supported lease, held tool fixture. No external send."""
import asyncio
import os
import time
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from backend.tests.test_worker_supervision import HeldTool, client
from backend.tests.test_lease_clock import database_clock, lease_until
from backend.app.worker import Worker

@pytest.mark.asyncio
async def test_rollback_overlap(client,monkeypatch):
    url=make_url(os.environ['RELAY_TEST_POSTGRES_URL'])
    assert (url.host,url.port)==('127.0.0.1',55433)
    h=HeldTool(client,monkeypatch)
    s=h.store
    assert s.lease_seconds==5 and s.engine.dialect.name=='postgresql'
    key=h.run_id
    beats=[]
    original=s.heartbeat
    def observed(*args):
        t=time.monotonic()
        answer=original(*args)
        beats.append((answer,round(time.monotonic()-t,3)))
        return answer
    monkeypatch.setattr(s,'heartbeat',observed)
    first=asyncio.create_task(h.start())
    await asyncio.wait_for(h.in_flight.wait(),5)
    assert beats[0][0] is False
    async def until(fn):
        async with asyncio.timeout(6):
            while not fn():
                await asyncio.sleep(.015)
    with Session(s.engine) as hold:
        assert s._fence(hold,key,h.worker.owner)
        pid=hold.scalar(text('select pg_backend_pid()'))
        def waiting():
            with s.engine.connect() as c:
                return c.scalar(text("select exists(select from pg_stat_activity where :pid=any(pg_blocking_pids(pid)))"),{'pid':pid})
        await until(waiting)
        print('old lease remaining at block',round(lease_until(s,key)-database_clock(s),3))
        await asyncio.sleep(4.12)
        assert len(beats)==1
        print('old lease remaining at rollback',round(lease_until(s,key)-database_clock(s),3))
        hold.rollback()
    await until(lambda:len(beats)>1)
    left=lease_until(s,key)-database_clock(s)
    print('heartbeat (answer, seconds)', beats[1], 'new remaining',round(left,3),'next scheduled in 1.5 to 1.833 s')
    assert beats[1][0] is False and 0<left<1.5
    assert s.claim_next('B') is None
    await until(lambda:database_clock(s)>lease_until(s,key))
    job=s.claim_next('B')
    assert job and job['id']==key
    assert not first.done() and not h.completed and len(beats)==2
    print('B claimed while A still running, marker present',bool(job.get('write_nodes')))
    assert not s.worker_event(key,h.worker.owner,{'kind':'node','node_id':'input','status':'running'})
    print('A stale event refused')
    b=Worker(s)
    job['_claim_owner']='B'
    await b.execute(job)
    print('B final status',s.run(key)['status'],'error',s.run(key).get('error'))
    assert s.run(key)['status']=='failed'
    h.release.set()
    await asyncio.wait_for(first,4)
    print('A held fixture completions after takeover',len(h.completed),'unsettled marker preserved',bool(s.run(key).get('write_nodes')))
    assert h.completed==['sent'] and s.run(key).get('write_nodes')
