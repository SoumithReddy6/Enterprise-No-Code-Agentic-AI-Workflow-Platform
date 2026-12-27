"""Mutant R30, first form: the rollback command with connect() in place of begin(). Run from the source tree."""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from alembic import command
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from backend.app import schema
from backend.app.storage import Store
from backend.tests.test_parallel_accounting import database
for kind in ('sqlite', 'postgres'):
    with tempfile.TemporaryDirectory() as tmp, database(kind, Path(tmp)) as url:
        Store(url, Fernet.generate_key()).engine.dispose()
        with create_engine(url).connect() as c: command.downgrade(schema._config(c), '0007_action_result_digest')
        with create_engine(url).connect() as c: print(kind, 'connect(): a new connection reads', schema.current_revision(c))
