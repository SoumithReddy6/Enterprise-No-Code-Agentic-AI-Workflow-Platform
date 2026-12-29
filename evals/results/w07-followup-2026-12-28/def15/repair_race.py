"""DEF-15: a damaged document is repaired, and the run ends, between the two reads of one request.

    python repair_race.py        (from the source tree; RELAY_TEST_POSTGRES_URL for PostgreSQL)

Codex's second.py (evals/results/w07-recheck3-2026-12-28/) shows this for the run list. This probe has the run page too.
"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy import event
from backend.app.storage import DAMAGED_RUN, Store
from backend.tests.test_compiler import sample
from backend.tests.test_claim_rules import save_text, stored
from backend.tests.test_parallel_accounting import database

for kind in ("sqlite", "postgres"):
    for name, read in (("list", lambda s, i: s.runs()[0]), ("run page", lambda s, i: s.run(i))):
        with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
            store, writer = Store(url, Fernet.generate_key()), Store(url, Fernet.generate_key())
            id = store.create_run(sample(), "test")["id"]
            assert store.claim_next("A")["id"] == id
            good = stored(store, id)
            save_text(store, id, b"[]")
            state = {"rejected": False, "done": False}

            def repair(conn, cursor, sql, *_):
                # The read without the JSON columns comes directly after the read that refused the document.
                if "FROM runs" in sql and "runs.name" in sql and "runs.data" not in sql and not state["done"]:
                    state["done"] = True
                    save_text(writer, id, good)
                    assert writer.finish_run(id, "A", "success", output="repaired")

            event.listen(store.engine, "before_cursor_execute", repair)
            row = read(store, id)
            event.remove(store.engine, "before_cursor_execute", repair)
            again = read(store, id)
            assert state["done"]
            print(f"{kind:8} | {name:8} | status {row['status']:7} output {row['output']!r:10} damage message {row['error'] == DAMAGED_RUN!s:5}"
                  f" | next read: status {again['status']} output {again['output']!r} damage message {again['error'] == DAMAGED_RUN}")
            store.engine.dispose(); writer.engine.dispose()
