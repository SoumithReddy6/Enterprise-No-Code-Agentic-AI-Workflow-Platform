"""R12: the first form of mutant R30 against the present guide. Run from the source tree, with RELAY_TEST_POSTGRES_URL.

The guide's command and the same command with connect() in place of begin(), on SQLite and PostgreSQL: a rollback
that succeeds, a commit that fails, and a last read of the revision that fails.
"""
import os, re, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect
from backend.app import schema
from backend.app.storage import Store
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database

guide, = (block for block in re.findall(r'```bash\n(.*?)```', Path('docs/operations.md').read_text(), re.S) if 'downgrade' in block)
begin = 'with engine.begin() as connection:\n    command'
assert guide.count(begin) == 1
forms = {'guide': guide, 'connect': guide.replace(begin, begin.replace('begin', 'connect'))}
event = 'from sqlalchemy import event\nfrom sqlalchemy.engine import Engine\n'
faults = {'none': '',
          'commit fails': event + "event.listen(Engine, 'commit', lambda c: c.exec_driver_sql('SELECT * FROM the_commit_fails'))\n",
          'last read fails': 'import atexit\nimport backend.app.schema as schema\ndef current_revision(connection): raise RuntimeError("the read failed")\nschema.current_revision = current_revision\n'}
for kind in ('sqlite', 'postgres'):
    for fault, hook in faults.items():
        for name, command in forms.items():
            with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
                store = Store(url, Fernet.generate_key())
                store.create_run(sample(), 'go')
                store.engine.dispose()
                Path(tmp, 'sitecustomize.py').write_text(hook)
                env = {**os.environ, 'PYTHONPATH': os.pathsep.join([tmp, os.getcwd()]), 'DATA_DIR': tmp, 'DATABASE_URL': url}
                done = subprocess.run(['bash', '-c', command.replace('.venv/bin/python', f"'{sys.executable}'")], cwd=tmp, env=env, capture_output=True, text=True, timeout=60)
                engine = create_engine(url)
                with engine.connect() as connection:
                    print(f'{kind:8} | {fault:15} | {name:7} | exit {done.returncode} | printed {done.stdout.strip() or "nothing":45} | revision {schema.current_revision(connection)}'
                          f' | attempts {any(c["name"] == "attempts" for c in inspect(connection).get_columns("execution_jobs"))} | scheduler_tenants {inspect(connection).has_table("scheduler_tenants")}')
                engine.dispose()
