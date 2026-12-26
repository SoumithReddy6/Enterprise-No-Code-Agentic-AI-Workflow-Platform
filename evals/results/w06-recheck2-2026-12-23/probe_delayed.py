"""Run on SQLite only on pre-W06 and HEAD. No actual external requests."""
import asyncio, time
import pytest
from backend.tests.test_worker_supervision import HeldTool, client

@pytest.mark.asyncio
async def test_delayed_call(client,monkeypatch):
    h=HeldTool(client,monkeypatch)
    s=h.store
    s.lease_seconds=5
    real=s.heartbeat
    clock=time.monotonic
    times=[]
    caller_cancelled=asyncio.Event()
    receiver_release=asyncio.Event()
    service=[]
    pending=[]
    async def receiver():
        await receiver_release.wait()
        service.append('complete')
    async def execute(*args):
        # Simulate a service that accepted the request before the client was cancelled.
        pending.append(asyncio.create_task(receiver()))
        h.in_flight.set()
        try: await asyncio.Event().wait()
        finally: caller_cancelled.set()
    monkeypatch.setattr(h.worker.tools,'execute',execute)
    def slow(key,owner):
        times.append(clock())
        if len(times)==2: time.sleep(5.5)
        return real(key,owner,lease_seconds=5)
    monkeypatch.setattr(s,'heartbeat',slow)
    a=asyncio.create_task(h.worker.execute(s.claim_next(h.worker.owner,lease_seconds=5)))
    await asyncio.wait_for(h.in_flight.wait(),4)
    async with asyncio.timeout(10):
        while len(times)<2: await asyncio.sleep(.01)
        while not s.claim_next('B',lease_seconds=5): await asyncio.sleep(.025)
    stale=s.worker_event(h.run_id,h.worker.owner,{'kind':'node','node_id':'input','status':'running'})
    print('B takeover after second call start',round(clock()-times[1],3),'A active',not a.done(),'stale event accepted',stale)
    assert not a.done() and not stale
    await asyncio.wait_for(a,4)
    assert caller_cancelled.is_set() and not service
    print('A stops after',round(clock()-times[1],3),'s, marker still present',bool(s.run(h.run_id).get('write_nodes')))
    receiver_release.set()
    await asyncio.gather(*pending)
    print('independent receiver completions after client cancellation',len(service))
