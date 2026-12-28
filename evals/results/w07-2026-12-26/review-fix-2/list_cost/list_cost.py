"""R9: the time and the memory of one run list on SQLite, 100 runs. Run from the source tree of each side.

    python list_cost.py <checkpoints in each document>

20 gives documents of about 22 KB, 850 gives about 1 MB. Two timed reads, then the peak of a third read.
"""
import json, os, sys, tempfile, time, tracemalloc
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
from backend.app.storage import RunRecord, Store

with tempfile.TemporaryDirectory() as tmp:
    store = Store(f'sqlite:///{tmp}/runs.db', Fernet.generate_key())
    with Session(store.engine) as s:
        for i in range(100):
            data = {'output': f'out {i}', 'error': '', 'finished_at': 't',
                    'checkpoints': {f'n{j}': {'text': f'{i} {j} some words of a "document"\n' * 30, 'n': j} for j in range(int(sys.argv[1]))}}
            s.add(RunRecord(id=f'r{i:04}', tenant_id='local', created_at='t', status='success', name='x', data=data))
        s.commit()
    times = []
    for _ in range(2):
        start = time.perf_counter()
        assert len(store.runs_page()['items']) == 100
        times.append(f'{(time.perf_counter() - start) * 1000:.1f}')
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    store.runs_page()
    peak = (tracemalloc.get_traced_memory()[1] - base) / 1e6
    print(f'document {len(json.dumps(data)):,} bytes | 100 runs | {" and ".join(times)} ms | peak {peak:.2f} MB')
    store.engine.dispose()
