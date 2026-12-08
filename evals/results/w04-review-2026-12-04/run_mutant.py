"""Run one unmodified, copied W04 mutant with a 270-second process-group limit.

Usage: <venv python> run_mutant.py <scratch root> M00|M01|M02
Uses only scratch archives, loopback fixtures and disposable PostgreSQL on 55433.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from sqlalchemy.engine import URL
import yaml

scratch, mid = Path(sys.argv[1]), sys.argv[2]
out = scratch / ('fresh-' + mid)
out.mkdir()
env = dict(os.environ)
for key in ('DATABASE_URL', 'RELAY_TEST_POSTGRES_URL', 'DATA_DIR', 'PYTHONPATH'):
    env.pop(key, None)
service = yaml.safe_load((scratch / 'head/compose.yaml').read_text())['services']['postgres']['environment']
env['MILESTONE_POSTGRES_URL'] = URL.create(
    'postgresql+psycopg', username=service['POSTGRES_USER'], password=service['POSTGRES_PASSWORD'],
    host='127.0.0.1', port=55433, database=service['POSTGRES_DB']).render_as_string(hide_password=False)
args = [sys.executable, str(scratch / 'runner/mutants.py'), str(scratch / 'head'), str(out), mid]
started = time.monotonic()
with (out / 'console.txt').open('w') as log:
    process = subprocess.Popen(args, cwd=scratch, env=env, stdout=log, stderr=subprocess.STDOUT,
                               start_new_session=True)
    try:
        code = process.wait(timeout=270)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        code = 124
result = {'id': mid, 'exit_code': code, 'seconds': round(time.monotonic() - started, 3),
          'timeout_seconds': 270}
(out / 'process.json').write_text(json.dumps(result, indent=2) + '\n')
summary = scratch / 'runner/summary.json'
if summary.exists():
    (out / 'summary.json').write_bytes(summary.read_bytes())
print(json.dumps(result))
print((out / 'console.txt').read_text()[-2000:])
sys.exit(code)
