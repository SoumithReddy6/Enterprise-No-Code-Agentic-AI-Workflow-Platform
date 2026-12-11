"""Dump the ORM schema of a Relay checkout, to prove a typing change leaves it unchanged (W01).

Imports the application from the checkout given as the first argument, registers every
feature table (the same imports Store.__init__ makes), and writes one JSON document:

- for each table, CREATE TABLE and CREATE INDEX statements compiled for SQLite and PostgreSQL;
- for each column: type, nullable, primary key, index, unique, autoincrement, default and
  server default (a callable default is named by its module, qualified name and bytecode digest);
- table constraints (kind, name, columns, text).

Two dumps that are equal mean the database schema and the ORM column defaults are equal.

    python dump_schema.py <checkout> <out.json>
"""

import hashlib
import importlib
import inspect
import json
import sys
from pathlib import Path

root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(root))

from sqlalchemy.dialects import postgresql, sqlite  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

storage = importlib.import_module('backend.app.storage')
for name in ('readiness', 'operator_metrics', 'approvals', 'tool_service', 'agent_memory', 'schema'):
    importlib.import_module(f'backend.app.{name}')
metadata = storage.Base.metadata


def default(value):
    if value is None:
        return None
    arg = getattr(value, 'arg', value)
    if callable(arg):
        arg = inspect.unwrap(arg)  # SQLAlchemy wraps a callable default to take a context
        code = getattr(arg, '__code__', None)
        digest = hashlib.sha256(code.co_code + repr(code.co_consts).encode()).hexdigest()[:16] if code else None
        return {'callable': f"{getattr(arg, '__module__', '')}.{getattr(arg, '__qualname__', repr(arg))}", 'code': digest}
    return {'value': repr(arg.text if hasattr(arg, 'text') else arg)}


def constraint(c):
    return {
        'kind': type(c).__name__,
        'name': c.name,
        'columns': [col.name for col in getattr(c, 'columns', [])],
        'text': str(getattr(c, 'sqltext', '')),
    }


tables = {}
for table in sorted(metadata.tables.values(), key=lambda t: t.name):
    tables[table.name] = {
        'ddl': {
            dialect.name: [str(CreateTable(table).compile(dialect=dialect)).strip()]
            + sorted(str(CreateIndex(i).compile(dialect=dialect)).strip() for i in table.indexes)
            for dialect in (sqlite.dialect(), postgresql.dialect())
        },
        'columns': [
            {
                'name': c.name,
                'type': repr(c.type),
                'nullable': c.nullable,
                'primary_key': c.primary_key,
                'index': c.index,
                'unique': c.unique,
                'autoincrement': str(c.autoincrement),
                'default': default(c.default),
                'server_default': default(c.server_default),
                'onupdate': default(c.onupdate),
            }
            for c in table.columns
        ],
        'constraints': sorted((constraint(c) for c in table.constraints), key=json.dumps),
    }
out.write_text(json.dumps(tables, indent=1, sort_keys=True) + '\n')
print(f'{len(tables)} tables, {sum(len(t["columns"]) for t in tables.values())} columns -> {out}')
