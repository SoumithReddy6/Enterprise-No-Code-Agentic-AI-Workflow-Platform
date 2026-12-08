"""Run the real PG oracle while changing an unused scratch source at a file barrier.

The storage check must reject its own source-integrity result. Check whether W04's
unmodified pg() oracle preserves that rejection. No source in the user's repo is edited.
Usage: <venv python> probe_pg_integrity.py <scratch root>
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from sqlalchemy.engine import URL
import yaml

scratch = Path(sys.argv[1])
head = scratch / 'head'
out = scratch / 'pg-integrity-real'
out.mkdir()
marker = head / 'scripts/w04_review_integrity_marker.py'
if marker.exists():
    raise SystemExit('Refuse to overwrite an existing marker')
marker.write_text('VALUE = 0\n')
spec = importlib.util.spec_from_file_location('w04_integrity_runner', scratch / 'runner/mutants.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
service = yaml.safe_load((head / 'compose.yaml').read_text())['services']['postgres']['environment']
os.environ['MILESTONE_POSTGRES_URL'] = URL.create(
    'postgresql+psycopg', username=service['POSTGRES_USER'], password=service['POSTGRES_PASSWORD'],
    host='127.0.0.1', port=55433, database=service['POSTGRES_DB']).render_as_string(hide_password=False)
for key in ('DATABASE_URL', 'RELAY_TEST_POSTGRES_URL', 'DATA_DIR', 'PYTHONPATH'):
    os.environ.pop(key, None)
stop = threading.Event()
observed = {}


def invalidate_source():
    # This file is opened inside repeat_crash(), after main() freezes all source hashes.
    barrier = out / 'pg/repeat-postgres/api-0.log'
    deadline = time.monotonic() + 60
    while not stop.is_set() and time.monotonic() < deadline:
        if barrier.exists():
            marker.write_text('VALUE = 1\n')
            observed['barrier_reached'] = True
            return
        stop.wait(.025)
    observed['barrier_reached'] = False


real_run = subprocess.run


def record_exit(*args, **kwargs):
    result = real_run(*args, **kwargs)
    observed['child_exit'] = result.returncode
    return result


thread = threading.Thread(target=invalidate_source)
thread.start()
started = time.monotonic()
try:
    module.subprocess.run = record_exit
    rows, errors, refusal = {}, {}, None
    try:
        rows, errors = module.pg(head, out)
    except SystemExit as exc:
        refusal = str(exc)
    report = json.loads((out / 'pg/report.json').read_text())
    result = {**observed, 'report_passed': report['passed'],
              'source_files_changed': report['source_files_changed'],
              'row_results_returned_by_oracle': rows, 'errors_returned_by_oracle': errors,
              'oracle_refusal': refusal,
              'oracle_accepts_as_passed': bool(rows) and all(v == 'passed' for v in rows.values()),
              'seconds': round(time.monotonic() - started, 3)}
    assert observed.get('barrier_reached') and observed.get('child_exit') == 1, result
    assert report['rows'][0]['passed'] is True and report['passed'] is False, result
    assert report['source_files_changed'] == ['scripts/w04_review_integrity_marker.py'], result
    assert refusal and 'sources changed during the check' in refusal and not result['oracle_accepts_as_passed'], result
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
finally:
    module.subprocess.run = real_run
    stop.set()
    thread.join(timeout=2)
    marker.unlink()
