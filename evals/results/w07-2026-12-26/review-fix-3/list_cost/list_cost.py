"""R14 to R16: the time and the memory of one run list, 100 runs. Run from the source tree of each side, alone.

    python list_cost.py <label> <sqlite | postgres> <checkpoints in each document>

20 gives documents of about 22 KB, 850 gives about 1 MB. The median of 7 timed reads after one warm read, then the
peak of the Python memory in one more read. PostgreSQL needs RELAY_TEST_POSTGRES_URL (each run uses its own schema).
"""
import json, os, statistics, sys, tempfile, time, tracemalloc
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
from backend.app.storage import RunRecord, Store
from backend.tests.test_parallel_accounting import database

label, kind, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
    store = Store(url, Fernet.generate_key())
    with Session(store.engine) as s:
        for i in range(100):
            data = {'output': f'out {i}', 'error': '', 'finished_at': 't',
                    'checkpoints': {f'n{j}': {'text': f'{i} {j} some words of a "document"\n' * 30, 'n': j} for j in range(size)}}
            s.add(RunRecord(id=f'r{i:04}', tenant_id='local', created_at='t', status='success', name='x', data=data))
        s.commit()
    times = []
    for _ in range(8):
        start = time.perf_counter()
        assert len(store.runs_page()['items']) == 100
        times.append((time.perf_counter() - start) * 1000)
    times = times[1:]
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    store.runs_page()
    peak = (tracemalloc.get_traced_memory()[1] - base) / 1e6
    print(f'RESULT {label:14} | {kind:8} | document {len(json.dumps(data)):>7,} bytes | median {statistics.median(times):6.1f} ms '
          f'({min(times):.1f}-{max(times):.1f}) | peak {peak:5.2f} MB')
    store.engine.dispose()
