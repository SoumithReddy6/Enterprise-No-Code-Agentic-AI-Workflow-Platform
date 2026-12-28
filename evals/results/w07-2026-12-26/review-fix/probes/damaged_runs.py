"""What the API, the claim and the approval expiry give today for a damaged run document."""
import json, os, sys, tempfile, time
from pathlib import Path
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
sys.path.insert(0, os.getcwd())
from backend.app import approvals
from backend.app.accounting_state import zero_snapshot
from backend.app.main import create_app
from backend.app.storage import Store
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

FORMS = {'list': '["x"]', 'null': 'null', 'string': '"x"', 'number': '5', 'invalid': '{"status": ', 'utf8': None}

def damage(store, id, form):
    sqlite = store.engine.dialect.name == 'sqlite'
    with store.engine.begin() as c:
        if form == 'utf8':
            c.exec_driver_sql("UPDATE runs SET data = CAST(X'7b2261223a2022ff227d' AS TEXT) WHERE id=?", (id,))
        else:
            c.execute(text('UPDATE runs SET data = ' + (':d' if sqlite else 'CAST(:d AS JSON)') + ' WHERE id=:id'), {'d': FORMS[form], 'id': id})

def show(call):
    try: r = call()
    except Exception as exc: return f'raises {type(exc).__name__}: {str(exc).splitlines()[0][:90]}'
    if hasattr(r, 'status_code'): return f'HTTP {r.status_code} {r.text[:200]}'
    return f'returns {str(r)[:120]}'

kinds = sys.argv[1:] or ['sqlite']
for kind in kinds:
    for form in FORMS:
        if kind == 'postgres' and form in ('invalid', 'utf8'): continue
        with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
            key = Fernet.generate_key(); s = Store(url, key)
            bad = s.create_run(sample(), 'bad')['id']; good = s.create_run(sample(), 'good')['id']
            damage(s, bad, form)
            print(f'== {kind} {form}')
            with TestClient(create_app(url, key, auth_enabled=False, embedded_worker=False), raise_server_exceptions=False) as c:
                print('  list  ', show(lambda: c.get('/api/runs'))[:160])
                print('  page  ', show(lambda: c.get(f'/api/runs/{bad}')))
                print('  events', show(lambda: s.run_events(bad)))
                print('  cancel', show(lambda: c.post(f'/api/runs/{bad}/cancel')))
                with s.engine.begin() as con: con.execute(text("UPDATE runs SET status='failed' WHERE id=:i"), {'i': bad})
                print('  resume', show(lambda: c.post(f'/api/runs/{bad}/resume')))
                with s.engine.begin() as con: con.execute(text("UPDATE runs SET status='queued' WHERE id=:i"), {'i': bad})
                print('  claim ', show(lambda: s.claim_next('A')))
            # A run that waits for an approval, is damaged, and its approval expires.
            with s.engine.begin() as con: con.execute(text("UPDATE execution_jobs SET status='failed' WHERE run_id=:i"), {'i': bad})
            s.claim_next('A')  # good
            p = {'payload': {'url': 'https://example.com', 'body': '{}'}, 'connection_id': 'c'}
            approvals.pause(s, good, 'A', approvals.ApprovalPause('send', 'send', 'send', p), accounting=zero_snapshot())
            a = s.run(good)['approvals'][0]
            damage(s, good, form)
            print('  decide', show(lambda: approvals.decide(s, good, 'local', a['id'], a['digest'], 'approve')))
            with s.engine.begin() as con: con.execute(text('UPDATE run_approvals SET expires_at=0'))
            print('  expire', show(lambda: approvals.expire_pending(s)))
            print('  start ', show(lambda: Store(url, Fernet.generate_key())))
            s.engine.dispose()
