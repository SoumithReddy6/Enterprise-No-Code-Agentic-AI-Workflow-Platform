"""The documented rollback with the real previous build (bacd066). Each build runs in its own process.

Usage: rollback_old_build.py OLD NEW   (two source trees; RELAY_TEST_POSTGRES_URL for PostgreSQL)
"""
import os, re, shlex, subprocess, sys, tempfile
from pathlib import Path
from cryptography.fernet import Fernet
old, new = (Path(a).resolve() for a in sys.argv[1:3])
sys.path.insert(0, str(new))
from backend.tests.test_parallel_accounting import database  # noqa: E402

KEY = Fernet.generate_key().decode()  # One key for all processes of this run.
def build(tree, url, code):
    done = subprocess.run([sys.executable, '-c', 'import sys\nfrom sqlalchemy import text\nfrom backend.app.storage import Store\n'
        'from backend.tests.test_compiler import sample\ns = Store(sys.argv[1], sys.argv[2])\n' + code, url, KEY], cwd=tree, capture_output=True, text=True)
    return done.stdout.strip() or done.stderr.strip().splitlines()[-1].split('. ')[0]

guide = (new / 'docs/operations.md').read_text()
command, = [b for b in re.findall(r'```bash\n(.*?)```', guide, re.DOTALL) if 'downgrade' in b]
COUNTS = "print([tuple(r) for r in s.engine.connect().execute(text('SELECT status, attempts FROM execution_jobs ORDER BY created'))])"
for kind in ('sqlite', 'postgres'):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        print(f'== {kind}')
        print('new build, one run released and one queued:', build(new, url, "a = s.create_run(sample(), 'a')['id']; s.create_run(sample(), 'b'); s.claim_next('w'); s.release(a, 'w')\n" + COUNTS))
        print('old build on 0008:', build(old, url, "print('started')"))
        env = {**os.environ, 'DATABASE_URL': url, 'PYTHONPATH': str(new)}
        done = subprocess.run(['bash', '-c', command.replace('.venv/bin/python', shlex.quote(sys.executable))], cwd=tmp, env=env, capture_output=True, text=True)
        print('documented command: exit', done.returncode, '|', done.stdout.strip())
        print('old build after it:', build(old, url, "r = s.claim_next('old'); s.release(r['id'], 'old'); print('started, claimed and released', r['message'])"))
        print('new build again:', build(new, url, COUNTS))
