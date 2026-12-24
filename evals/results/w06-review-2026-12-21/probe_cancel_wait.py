"""Observe cancel latency with a real row lock and the default lease."""
import asyncio
import time
import httpx
from sqlalchemy.orm import Session
import pytest
from backend.tests.test_worker_supervision import client, HeldTool

@pytest.mark.asyncio
async def test_cancel_lock(client, monkeypatch):
    held = HeldTool(client, monkeypatch)
    s = held.store
    assert s.engine.dialect.name == 'postgresql' and s.lease_seconds == 30
    renew, request = s.heartbeat, s.request_cancel
    times = {}
    def beat(*args, **kwargs):
        start = time.monotonic()
        answer = renew(*args, **kwargs)
        if answer is True:
            times['beat_start'] = start
            times['beat_received'] = time.monotonic()
        elif answer is False:
            times['initial'] = time.monotonic()
        return answer
    monkeypatch.setattr(s,'heartbeat',beat)
    with Session(s.engine) as blocker:
        def cancel(*args):
            status = request(*args)
            times['requested'] = time.monotonic()
            assert s._fence(blocker, held.run_id, held.worker.owner)
            return status
        monkeypatch.setattr(s,'request_cancel',cancel)
        run = asyncio.create_task(held.start())
        await asyncio.wait_for(held.in_flight.wait(), 5)
        assert 'initial' in times
        async with httpx.AsyncClient(transport=httpx.ASGITransport(client.app),base_url='http://testserver') as http:
            response = await http.post(f'/api/runs/{held.run_id}/cancel')
        times['api_return'] = time.monotonic()
        await asyncio.sleep(1.5)
        times['unlock'] = time.monotonic()
    await run
    print('seconds from cancel commit', {k:round(t-times['requested'],3) for k,t in sorted(times.items())})
    print('route status',response.json()['status'],'final status',s.run(held.run_id)['status'])
    assert times['beat_start'] < times['unlock'] <= times['beat_received']
    assert not held.completed and s.run(held.run_id)['status']=='cancelled'
