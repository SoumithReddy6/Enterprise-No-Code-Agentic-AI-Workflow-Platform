"""Run in scratch alongside W06 tests. No external services."""
import asyncio
import pytest
from sqlalchemy import event
from backend.tests.test_worker_supervision import HeldTool, client
from backend.tests.test_lease_clock import store, sample

@pytest.mark.asyncio
@pytest.mark.parametrize('how', ['supervisor_cancel','cancel_and_read_error','heartbeat_cancel','wait_error'])
async def test_cleanup(how, client, monkeypatch):
    held = HeldTool(client, monkeypatch)
    beat = held.store.heartbeat
    def heartbeat(*a):
        if how == 'heartbeat_cancel' and held.in_flight.is_set():
            raise asyncio.CancelledError()
        return beat(*a)
    monkeypatch.setattr(held.store,'heartbeat',heartbeat)
    waiting = asyncio.Event()
    async def wait(tasks, *, timeout):
        await held.in_flight.wait()
        waiting.set()
        if how == 'wait_error':
            raise RuntimeError('wait failed')
        if how != 'heartbeat_cancel':
            await asyncio.Event().wait()
    monkeypatch.setattr(asyncio,'wait',wait)
    if how == 'cancel_and_read_error':
        def broken(*a):
            raise RuntimeError('read failed')
        monkeypatch.setattr(held.store,'cancel_requested',broken)
    task = asyncio.create_task(held.start())
    await asyncio.wait_for(waiting.wait(), 8)
    if how in ('supervisor_cancel','cancel_and_read_error'):
        task.cancel()
    if how == 'cancel_and_read_error':
        with pytest.raises(RuntimeError, match='read failed'):
            await task
    else:
        await task
    assert not [t for t in asyncio.all_tasks() if t.get_coro().__qualname__.endswith('.bounded_run')]
    held.release.set()
    await asyncio.sleep(.1)
    assert not held.completed
    assert held.store.run(held.run_id)['status']=={'wait_error':'failed','cancel_and_read_error':'running'}.get(how,'queued')

def trace(store, fn):
    actions = []
    def on_sql(conn, cursor, sql, *rest):
        actions.append((conn.get_transaction(), sql))
    def on_commit(conn):
        actions.append((conn.get_transaction(), 'commit'))
    event.listen(store.engine, 'before_cursor_execute', on_sql)
    event.listen(store.engine, 'commit', on_commit)
    try:
        result = fn()
    finally:
        event.remove(store.engine, 'before_cursor_execute', on_sql)
        event.remove(store.engine, 'commit', on_commit)
    assert actions[0][0] is not None and len(set(tx for tx,_ in actions))==1
    sql = [q for tx,q in actions]
    assert sql[-1]=='commit'
    assert sql[0].startswith('UPDATE execution_jobs SET ') and 'lease_until >' in sql[0]
    assert all('execution_jobs.'+k in sql[0] for k in ('owner','run_id','status'))
    return result, sql

def test_statement_and_commit(store):
    key = store.create_run(sample(),'go')['id']
    store.claim_next('A')
    for owner, expected in [('B', None),('A',False),('A',True)]:
        if expected is True:
            store.request_cancel(key)
        state,sql = trace(store, lambda: store.heartbeat(key,owner))
        assert state is expected and len(sql)==2 and 'RETURNING' in sql[0]

def test_fenced_writes(store):
    key = store.create_run(sample(),'go')['id']
    store.claim_next('A')
    for call in (lambda:store.worker_event(key,'A',{'kind':'node','node_id':'input','status':'running'}),
                 lambda:store.mark_write(key,'A','action'),
                 lambda:store.settle_write(key,'A','action','answer'),
                 lambda:store.finish_run(key,'A','success')):
        _,sql=trace(store,call)
        assert sql[0].startswith('UPDATE execution_jobs SET owner=') and len(sql)>2
