"""A run whose saved document holds a number that JSON does not have: the page, the claims and the event stream.

Run from the source tree of each side, with RELAY_TEST_POSTGRES_URL. PostgreSQL refuses NaN and keeps 1e999.
"""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy import text
from backend.app.storage import Store
from backend.tests.test_claim_rules import api, sample, stored
from backend.tests.test_parallel_accounting import database


def refuse(name): raise ValueError(name)


def readable(raw):
    try: json.loads(raw, parse_constant=refuse)
    except ValueError as exc: return f'a browser cannot read it ({exc})'
    return 'a browser can read it'


for kind, number in (('sqlite', 'NaN'), ('sqlite', '1e999'), ('postgres', '1e999')):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        store, cast = Store(url, Fernet.generate_key()), 'TEXT' if kind == 'sqlite' else 'JSON'
        odd = store.create_run(sample(), 'go')['id']
        assert store.claim_next('w')['id'] == odd  # the claim writes the first event
        store.release(odd, 'w')
        healthy = store.create_run(sample(), 'go')['id']
        with store.engine.begin() as c:
            c.execute(text(f'UPDATE runs SET data = CAST(:v AS {cast}) WHERE id = :id'), {'v': stored(store, odd).decode()[:-1] + f', "score": {number}}}', 'id': odd})
            c.execute(text(f'UPDATE run_events SET payload = CAST(:v AS {cast}) WHERE run_id = :id'), {'v': f'{{"kind": "node", "score": {number}}}', 'id': odd})
        with api(store) as client: page = client.get(f'/api/runs/{odd}')
        print(f'{kind:8} | {number:5} | page    | HTTP {page.status_code}{", " + readable(page.content) if page.status_code == 200 else ""}')
        names, taken = {odd: 'the run with the number', healthy: 'the healthy run', None: 'nothing'}, []
        for _ in range(2):
            try: job = store.claim_next('w'); taken.append(names[job and job['id']])
            except Exception as exc: taken.append(f'raises {type(exc).__name__}')
        print(f'{kind:8} | {number:5} | 2 claims| {", ".join(taken)}')
        with store.engine.begin() as c: c.execute(text("UPDATE runs SET status = 'failed'"))  # so that the stream ends
        with api(store) as client: lines = client.get(f'/api/runs/{odd}/events').text.splitlines()
        print(f'{kind:8} | {number:5} | stream  | first event: {readable(next(line[6:] for line in lines if line.startswith("data: ")))}')
        store.engine.dispose()
