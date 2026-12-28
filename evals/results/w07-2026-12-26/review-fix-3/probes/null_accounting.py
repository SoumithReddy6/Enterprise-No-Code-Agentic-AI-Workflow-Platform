"""T09: a run whose saved accounting is the JSON text null. Run from the source tree, with and without the special case.

    python null_accounting.py <label>

Prints the row of the run list and how many runs the list read a second time.
"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy import event
from backend.app.storage import RunRecord, Store
from backend.tests.test_claim_rules import save_text
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

for kind in ('sqlite', 'postgres'):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        store, read = Store(url, Fernet.generate_key()), []
        run = store.create_run(sample(), 'go')['id']
        assert store.claim_next('A') and store.finish_run(run, 'A', 'success', output='the answer')
        save_text(store, run, b'null', 'accounting')
        def loaded(row, context): read.append(row.id)
        event.listen(RunRecord, 'load', loaded)
        try: rows = [store.runs()[0], store.runs_page()['items'][0]]
        finally: event.remove(RunRecord, 'load', loaded)
        shown = {tuple(row[key] for key in ('status', 'output', 'error')) for row in rows}
        print(f'{sys.argv[1]:7} | {kind:8} | {shown} | {len(read)} second reads for 2 lists')
        store.engine.dispose()
