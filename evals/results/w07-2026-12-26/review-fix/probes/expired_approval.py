"""One damaged run with an expired approval: does the worker loop still start a healthy run?"""
import asyncio, os, sys, tempfile
from pathlib import Path
from cryptography.fernet import Fernet
from sqlalchemy import text
sys.path.insert(0, os.getcwd())
from backend.app import approvals, worker as module
from backend.app.accounting_state import zero_snapshot
from backend.app.storage import Store
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

async def main(kind, broken):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        s = Store(url, Fernet.generate_key())
        waiting = s.create_run(sample(), 'waits')['id']
        assert s.claim_next('A')
        p = {'payload': {'url': 'https://example.com', 'body': '{}'}, 'connection_id': 'c'}
        approvals.pause(s, waiting, 'A', approvals.ApprovalPause('send', 'send', 'send', p), accounting=zero_snapshot())
        healthy = s.create_run(sample(), 'go')['id']
        with s.engine.begin() as c:
            c.execute(text('UPDATE run_approvals SET expires_at=0'))
            if broken: c.execute(text("UPDATE runs SET data='[]' WHERE id=:i"), {'i': waiting})
        w = module.Worker(s, concurrency=1); started = asyncio.Event()
        async def execute(run): started.set(); s.finish_run(run['id'], run['_claim_owner'], 'success', output='')
        w.execute = execute
        task = asyncio.create_task(w.serve())
        try: await asyncio.wait_for(started.wait(), 8); result = 'started'
        except TimeoutError: result = 'NOT started in 8 s'
        task.cancel(); await asyncio.gather(task, return_exceptions=True)
        print(kind, 'damaged' if broken else 'control', '-> healthy run', result, '| status', s.run_status(healthy))
        s.engine.dispose()
for kind in ('sqlite', 'postgres'):
    for broken in (False, True): asyncio.run(main(kind, broken))
