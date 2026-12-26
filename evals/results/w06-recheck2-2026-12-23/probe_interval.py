"""One sub-interval delay, controlled worker clock, real heartbeat in both databases."""
import asyncio
import pytest
import time
from types import SimpleNamespace
from backend.tests.test_worker_supervision import HeldTool, client, worker_module

@pytest.mark.asyncio
async def test_partial_delay(client,monkeypatch):
    h=HeldTool(client,monkeypatch)
    h.store.lease_seconds=6
    original=h.store.heartbeat
    clock=[100.0]
    def beat(*args):
        answer=original(*args)
        clock[0]+=.4
        return answer
    captured=[]
    real_wait=asyncio.wait
    async def record(tasks,*,timeout=None,**kw):
        captured.append(timeout)
        h.release.set()
        return await real_wait(tasks,timeout=.02,**kw)
    monkeypatch.setattr(h.store,'heartbeat',beat)
    monkeypatch.setattr(worker_module,'time',SimpleNamespace(monotonic=lambda:clock[0],perf_counter=time.perf_counter,time=time.time))
    monkeypatch.setattr(worker_module,'random',SimpleNamespace(uniform=lambda a,b:b))
    monkeypatch.setattr(worker_module.asyncio,'wait',record)
    await h.start()
    assert h.completed==['sent'] and captured
    print('duration 0.4 s, upper jitter, nominal interval 2.2 s, requested timeout',round(captured[0],4),'effective interval',round(.4+captured[0],4))
    assert captured[0]==pytest.approx(1.8)
