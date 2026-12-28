"""Alembic is the single authority for DDL, and adoption never guesses.

Covers the two supported initialisation paths, every startup state, and the invariant
that an unrecognised schema is a refusal rather than a best effort.
"""
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text
from backend.app import schema
from backend.app.storage import Store, Base
from backend.tests.test_compiler import sample
from backend.tests.test_parallel_accounting import database


def legacy_database(path):
    """A database as it existed before Alembic: tables present, no alembic_version.

    Built from the frozen 0001 snapshot rather than live models, because that is what a
    pre-Alembic database actually contains - and because a test that simulates a later
    revision must not accidentally build its objects into the 'old' database.
    """
    engine = create_engine(f'sqlite:///{path}')
    with engine.begin() as conn:
        schema.baseline_metadata().create_all(conn)
        conn.execute(text("INSERT INTO workflows (id,tenant_id,document,updated_at) "
                          "VALUES ('w1','local',:doc,'2026-01-01')"),
                     {'doc': json.dumps({'version': 1, 'name': 'Kept', 'nodes': [], 'edges': []})})
    engine.dispose()
    return f'sqlite:///{path}'


# --------------------------------------------------------------------------- paths

def test_empty_database_is_created_at_head(tmp_path):
    store = Store(f'sqlite:///{tmp_path}/new.db', Fernet.generate_key())
    names = inspect(store.engine).get_table_names()
    assert 'alembic_version' in names
    with store.engine.begin() as conn:
        assert schema.current_revision(conn) == schema.head_revision()


def test_existing_database_is_verified_then_adopted_without_losing_data(tmp_path):
    url = legacy_database(tmp_path / 'legacy.db')
    store = Store(url, Fernet.generate_key())
    with store.engine.begin() as conn:
        assert schema.current_revision(conn) == schema.head_revision()
    assert [w['name'] for w in store.workflows('local')] == ['Kept']


def test_reopening_a_current_database_is_a_no_op(tmp_path):
    key = Fernet.generate_key()
    Store(f'sqlite:///{tmp_path}/x.db', key)
    store = Store(f'sqlite:///{tmp_path}/x.db', key)
    with store.engine.begin() as conn:
        assert schema.current_revision(conn) == schema.head_revision()


# --------------------------------------------------------------------------- refusals

def test_a_database_that_does_not_match_the_baseline_is_refused(tmp_path):
    """Adoption compares structure. An unexpected object is actionable, not ignored."""
    url = legacy_database(tmp_path / 'odd.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE leftover_v1 (id VARCHAR(8))'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'unexpected table leftover_v1' in str(exc.value)
    assert 'Back up the database' in str(exc.value)


def test_an_absent_table_is_created_during_adoption(tmp_path):
    """Creating a table an older build never had is lossless, and is exactly what the
    pre-Alembic startup did. Only what that step cannot fix becomes a refusal."""
    url = legacy_database(tmp_path / 'partial.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP TABLE agent_memories'))
    engine.dispose()
    store = Store(url, Fernet.generate_key())
    assert 'agent_memories' in inspect(store.engine).get_table_names()
    assert [w['name'] for w in store.workflows('local')] == ['Kept']


def test_a_column_the_adoption_step_cannot_add_is_refused(tmp_path):
    """create_all never alters an existing table, so a column missing here is a genuine
    mismatch: refuse with the exact difference rather than starting on a broken schema."""
    url = legacy_database(tmp_path / 'column.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        # Rebuild agent_memories without one of its declared columns.
        conn.execute(text('DROP TABLE agent_memories'))
        conn.execute(text('CREATE TABLE agent_memories (tenant_id VARCHAR(64), key VARCHAR(120))'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'missing column agent_memories.messages' in str(exc.value)


def test_an_unknown_revision_refuses_startup(tmp_path):
    key = Fernet.generate_key()
    store = Store(f'sqlite:///{tmp_path}/future.db', key)
    with store.engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num='9999_from_the_future'"))
    store.engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(f'sqlite:///{tmp_path}/future.db', key)
    message = str(exc.value)
    assert '9999_from_the_future' in message and 'newer Relay' in message


def test_behind_head_without_auto_upgrade_names_the_command(tmp_path, monkeypatch):
    """A deployment that does not migrate on boot must say exactly what to run."""
    key = Fernet.generate_key()
    engine = create_engine(f'sqlite:///{tmp_path}/behind.db')
    with engine.begin() as conn:
        schema.upgrade(conn, '0001_baseline')
    engine.dispose()
    assert schema.head_revision() != '0001_baseline'
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(f'sqlite:///{tmp_path}/behind.db', key, auto_upgrade=False)
    assert 'alembic upgrade head' in str(exc.value)


# --------------------------------------------------------------------------- authority

def test_models_and_migrations_agree(tmp_path):
    """Autogenerate against a freshly migrated database must produce nothing.

    This is the check that catches a table added to the models without a revision.
    """
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    engine = create_engine(f'sqlite:///{tmp_path}/diff.db')
    with engine.begin() as conn:
        schema.upgrade(conn)
    with engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={'compare_type': True})
        diff = compare_metadata(context, schema.target_metadata)
    ignorable = {'add_index', 'remove_index'}
    material = [d for d in diff if (d[0] if isinstance(d, tuple) else d[0][0]) not in ignorable]
    assert not material, material


def test_downgrade_then_reupgrade_restores_head(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/cycle.db')
    with engine.begin() as conn:
        schema.upgrade(conn)
    from alembic import command
    with engine.begin() as conn:
        command.downgrade(schema._config(conn), 'base')
        assert schema.current_revision(conn) is None
    with engine.begin() as conn:
        schema.upgrade(conn)
        assert schema.current_revision(conn) == schema.head_revision()


def test_every_declared_table_is_created_by_a_migration(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/all.db')
    with engine.begin() as conn:
        schema.upgrade(conn)
    live = {n for n in inspect(engine).get_table_names() if n != 'alembic_version'}
    assert live == set(schema.target_metadata.tables), live ^ set(schema.target_metadata.tables)


# --------------------------------------------------------------------------- frozen baseline

def write_later_revision(path, down_revision):
    """A realistic later revision on the current head: one new table and one new column."""
    path.write_text(f'''"""later

Revision ID: 9999_later
Revises: {down_revision}
"""
from alembic import op
import sqlalchemy as sa

revision = '9999_later'
down_revision = '{down_revision}'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('run_budgets',
        sa.Column('run_id', sa.String(length=64), primary_key=True),
        sa.Column('tokens', sa.Integer(), nullable=False))
    with op.batch_alter_table('runs') as batch:
        batch.add_column(sa.Column('budget_note', sa.String(length=64), nullable=True))


def downgrade():
    with op.batch_alter_table('runs') as batch:
        batch.drop_column('budget_note')
    op.drop_table('run_budgets')
''')


@pytest.fixture
def with_second_revision(tmp_path, monkeypatch):
    """Simulates a later revision: both the migration and the model change it describes.

    Adding only the migration would be a toothless test - live metadata and the frozen
    baseline would still agree, so repairing from the wrong one would go unnoticed.

    The migration environment is copied into tmp_path first. Writing a revision into the
    repository's own versions directory would make a second pytest process, a scenario
    run or a live API briefly observe a revision that does not exist.
    """
    import shutil
    import sqlalchemy as sa
    sandbox = tmp_path / 'migrations'
    shutil.copytree(schema.MIGRATIONS, sandbox,
                    ignore=shutil.ignore_patterns('__pycache__'))
    monkeypatch.setattr(schema, 'MIGRATIONS', sandbox)
    # Chain from the real head, so the simulated revision never forks the history.
    write_later_revision(sandbox / 'versions' / '9999_later.py', schema.head_revision())
    live = Base.metadata
    table = sa.Table('run_budgets', live,
                     sa.Column('run_id', sa.String(length=64), primary_key=True),
                     sa.Column('tokens', sa.Integer(), nullable=False))
    runs = live.tables['runs']
    note = sa.Column('budget_note', sa.String(length=64), nullable=True)
    runs.append_column(note)
    try:
        yield
    finally:
        live.remove(table)
        runs._columns.remove(note)


def test_legacy_adoption_survives_a_later_revision(tmp_path, with_second_revision):
    """The blocker this design exists for.

    Adoption must repair to the frozen 0001 shape and stamp 0001, so that 0002 then
    applies cleanly. Repairing with live metadata would create 0002's table early and
    the migration would collide on it.
    """
    assert schema.head_revision() == '9999_later', 'fixture did not take effect'
    url = legacy_database(tmp_path / 'v1.db')
    store = Store(url, Fernet.generate_key())
    with store.engine.begin() as conn:
        assert schema.current_revision(conn) == '9999_later'
    names = inspect(store.engine).get_table_names()
    assert 'run_budgets' in names, '0002 did not apply'
    assert 'budget_note' in {c['name'] for c in inspect(store.engine).get_columns('runs')}
    assert [w['name'] for w in store.workflows('local')] == ['Kept']


def test_the_frozen_baseline_does_not_drift_with_the_models(with_second_revision):
    """0001's snapshot must not acquire 0002's objects."""
    frozen = set(schema.baseline_metadata().tables)
    assert 'run_budgets' not in frozen
    assert 'budget_note' not in schema.baseline_metadata().tables['runs'].columns


# --------------------------------------------------------------------------- structure

def test_a_missing_unique_constraint_is_refused(tmp_path):
    """Uniqueness is correctness, not performance: adoption must not paper over it."""
    url = legacy_database(tmp_path / 'nouniq.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP TABLE allowed_models'))
        conn.execute(text('CREATE TABLE allowed_models (id VARCHAR(64) PRIMARY KEY, '
                          'tenant_id VARCHAR(64) NOT NULL, provider VARCHAR(24) NOT NULL, '
                          'model VARCHAR(100) NOT NULL, credential_id VARCHAR(128) NOT NULL, '
                          'enabled BOOLEAN NOT NULL)'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'missing unique constraint on allowed_models' in str(exc.value)


def test_a_wrong_column_type_is_refused(tmp_path):
    url = legacy_database(tmp_path / 'wrongtype.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP TABLE agent_memories'))
        conn.execute(text('CREATE TABLE agent_memories (tenant_id VARCHAR(64), '
                          'key VARCHAR(120), messages INTEGER NOT NULL)'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'agent_memories.messages type is INTEGER' in str(exc.value)


def test_a_missing_index_is_repaired_during_adoption(tmp_path):
    """Non-unique indexes are additive and lossless, so adoption adds them."""
    url = legacy_database(tmp_path / 'noindex.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP INDEX ix_runs_status'))
    engine.dispose()
    store = Store(url, Fernet.generate_key())
    assert 'ix_runs_status' in {i['name'] for i in inspect(store.engine).get_indexes('runs')}


# --------------------------------------------------------------------------- parity

def test_the_frozen_snapshot_matches_revision_0001_itself(tmp_path):
    """Without this, the snapshot and the fixtures built from it could drift together.

    Build a database by running 0001, then compare its real structure against the frozen
    metadata. Anything that differs means the snapshot no longer describes the revision
    it claims to, and every adoption decision made from it would be wrong.
    """
    engine = create_engine(f'sqlite:///{tmp_path}/rev0001.db')
    with engine.begin() as conn:
        schema.upgrade(conn, '0001_baseline')
    with engine.connect() as conn:
        assert schema.current_revision(conn) == '0001_baseline'
        assert schema.schema_differences(conn) == []


def test_a_wrong_index_column_is_refused(tmp_path):
    """The right name over the wrong column indexes nothing useful."""
    url = legacy_database(tmp_path / 'badindex.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP INDEX ix_runs_status'))
        conn.execute(text('CREATE INDEX ix_runs_status ON runs (name)'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert "index ix_runs_status on runs covers ['name']" in str(exc.value)


def test_an_unexpected_unique_constraint_is_refused(tmp_path):
    """An extra uniqueness rule changes what the application may store."""
    url = legacy_database(tmp_path / 'extrauniq.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('CREATE UNIQUE INDEX ux_runs_name ON runs (name)'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'unexpected unique constraint on runs(name)' in str(exc.value)


def test_a_shorter_column_is_refused(tmp_path):
    """Declared length is part of the contract: a narrower column silently truncates."""
    url = legacy_database(tmp_path / 'short.db')
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('DROP TABLE agent_memories'))
        conn.execute(text('CREATE TABLE agent_memories (tenant_id VARCHAR(8), '
                          'key VARCHAR(120), messages JSON NOT NULL)'))
    engine.dispose()
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert 'agent_memories.tenant_id type is VARCHAR(8)' in str(exc.value)


# --------------------------------------------------------------------------- 0002

def test_0002_backfills_the_source_of_existing_truncated_runs(tmp_path):
    """Every run truncated before 0002 had a confirmed cause; the rest have none."""
    engine = create_engine(f'sqlite:///{tmp_path}/0002.db')
    with engine.begin() as conn:
        schema.upgrade(conn, '0001_baseline')
        for id, truncated in (('cut', True), ('whole', False)):
            conn.execute(text("INSERT INTO runs (id,tenant_id,data,created_at,status,name,citation_counter,grounded,abstained,truncated) "
                              "VALUES (:id,'local','{}','2026-09-01','success','r',0,0,0,:t)"), {'id': id, 't': truncated})
    with engine.begin() as conn:
        schema.upgrade(conn, '0002_truncation_source')
        rows = dict(conn.execute(text('SELECT id, truncation_source FROM runs')).all())
    assert rows == {'cut': 'confirmed', 'whole': ''}
    with engine.begin() as conn:
        from alembic import command
        command.downgrade(schema._config(conn), '0001_baseline')
        assert 'truncation_source' not in {c['name'] for c in inspect(conn).get_columns('runs')}


# --------------------------------------------------------------------------- 0008

def test_0008_gives_every_job_its_tenant_and_no_attempts(tmp_path):
    """W07. A job with no run (DEF-07) keeps a NULL tenant; the claim closes it."""
    from alembic import command
    engine = create_engine(f'sqlite:///{tmp_path}/0008.db')
    with engine.begin() as conn:
        schema.upgrade(conn, '0007_action_result_digest')
        conn.execute(text("INSERT INTO runs (id,tenant_id,data,created_at,status,name,citation_counter,grounded,abstained,truncated) "
                          "VALUES ('r1','one','{}','2026-09-01','running','r',0,0,0,0)"))
        for id in ('r1', 'orphan'):
            conn.execute(text("INSERT INTO execution_jobs (run_id,status,owner,lease_until,cancel_requested,created) "
                              "VALUES (:id,'running','w',5,0,1)"), {'id': id})
    with engine.begin() as conn:
        schema.upgrade(conn, '0008_job_attempts')
        rows = {row.run_id: row for row in conn.execute(text('SELECT * FROM execution_jobs'))}
        assert (rows['r1'].tenant_id, rows['r1'].attempts, rows['r1'].owner, rows['r1'].lease_until) == ('one', 0, 'w', 5)
        assert (rows['orphan'].tenant_id, rows['orphan'].attempts) == (None, 0)
        # An API of the previous release can still queue a run while the workers restart.
        conn.execute(text("INSERT INTO execution_jobs (run_id,status,owner,lease_until,cancel_requested,created) VALUES ('old','queued','',0,0,2)"))
        assert conn.scalar(text("SELECT attempts FROM execution_jobs WHERE run_id='old'")) == 0
        assert 'scheduler_tenants' in inspect(conn).get_table_names()
    with engine.begin() as conn:
        command.downgrade(schema._config(conn), '0007_action_result_digest')
        assert not {'attempts', 'tenant_id'} & {c['name'] for c in inspect(conn).get_columns('execution_jobs')}
        assert 'scheduler_tenants' not in inspect(conn).get_table_names()
        assert conn.scalar(text('SELECT count(*) FROM execution_jobs')) == 3, 'the downgrade keeps the jobs'


@pytest.mark.parametrize('kind', ['sqlite', 'postgres'])
def test_the_rollback_command_in_the_operations_guide(kind, tmp_path):
    """W07 review R1. The previous build starts only on revision 0007, so the guide gives one command for it.

    The test runs that text as it is. It runs in a directory with no .env file, so it cannot reach another database.
    """
    root = Path(__file__).resolve().parents[2]
    blocks = [block for block in re.findall(r'```bash\n(.*?)```', (root / 'docs/operations.md').read_text(), re.DOTALL) if 'downgrade' in block]
    assert len(blocks) == 1 and blocks[0].count('.venv/bin/python') == 1, 'the guide must give exactly one rollback command'
    with database(kind, tmp_path) as url:
        env = {**os.environ, 'PYTHONPATH': str(root), 'DATA_DIR': str(tmp_path)}
        env.pop('DATABASE_URL', None)
        if kind == 'sqlite': url = f'sqlite:///{tmp_path}/workflows.db'  # The default of the API and the worker.
        else: env['DATABASE_URL'] = url
        key = Fernet.generate_key()
        store = Store(url, key)
        id = store.create_run(sample(), 'go')['id']
        assert store.claim_next('A')['id'] == id
        store.release(id, 'A')
        store.engine.dispose()
        done = subprocess.run(['bash', '-c', blocks[0].replace('.venv/bin/python', shlex.quote(sys.executable))],
                              cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == 'schema revision: 0007_action_result_digest'
        engine = create_engine(url)
        with engine.connect() as conn:
            assert schema.current_revision(conn) == '0007_action_result_digest'
            assert not {'attempts', 'tenant_id'} & {c['name'] for c in inspect(conn).get_columns('execution_jobs')}
            assert conn.execute(text('SELECT run_id, status FROM execution_jobs')).all() == [(id, 'queued')]
        engine.dispose()
        store = Store(url, key)  # The new build upgrades again. The run had one attempt before the rollback.
        with store.engine.connect() as conn:
            assert conn.execute(text('SELECT run_id, attempts, tenant_id FROM execution_jobs')).all() == [(id, 0, 'local')]
        assert store.claim_next('B')['id'] == id
        store.engine.dispose()


@pytest.mark.parametrize('kind', ['sqlite', 'postgres'])
def test_the_rollback_command_does_not_confirm_a_failed_commit(kind, tmp_path):
    """W07 re-check R6. The command printed revision 0007 before the commit, and then the commit failed.

    The guide continues only on the exit code 0 and that text, so a failed rollback must give neither.
    """
    root = Path(__file__).resolve().parents[2]
    guide = (root / 'docs/operations.md').read_text()
    block, = (block for block in re.findall(r'```bash\n(.*?)```', guide, re.DOTALL) if 'downgrade' in block)
    # Python imports sitecustomize by itself, so the command stays as it is in the guide.
    (tmp_path / 'sitecustomize.py').write_text(
        'from sqlalchemy import event\nfrom sqlalchemy.engine import Engine\n'
        "event.listen(Engine, 'commit', lambda connection: connection.exec_driver_sql('SELECT * FROM the_commit_fails'))\n")
    with database(kind, tmp_path) as url:
        store = Store(url, Fernet.generate_key())
        id = store.create_run(sample(), 'go')['id']
        store.engine.dispose()
        env = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(tmp_path), str(root)]), 'DATA_DIR': str(tmp_path), 'DATABASE_URL': url}
        done = subprocess.run(['bash', '-c', block.replace('.venv/bin/python', shlex.quote(sys.executable))],
                              cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
        assert 'the_commit_fails' in done.stderr, done.stderr
        assert done.returncode != 0 and 'schema revision' not in done.stdout, f'exit {done.returncode}, printed {done.stdout!r}'
        engine = create_engine(url)
        with engine.connect() as conn:
            assert schema.current_revision(conn) == '0008_job_attempts'
            assert conn.execute(text('SELECT run_id, status FROM execution_jobs')).all() == [(id, 'queued')]
        engine.dispose()


def test_the_guide_continues_only_after_a_confirmed_rollback():
    guide = (Path(__file__).resolve().parents[2] / 'docs/operations.md').read_text()
    section = guide[guide.index('### Upgrade to revision 0008, and roll back'):]
    step = ' '.join(re.search(r'\n4\. (.*?)\n5\. ', section, re.DOTALL).group(1).split())
    for part in ('exit code is 0', '`schema revision: 0007_action_result_digest`', 'restore the backup', 'do not start the old build'):
        assert part in step, step


# --------------------------------------------------------------------------- retired tables

# Verbatim from a database created before 4ec3f05 (2026-09-16) retired the legacy
# knowledge-base and VectorDB stores. Frozen here because CI checkouts have no history.
RETIRED_DDL = [
    'CREATE TABLE knowledge_bases ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE knowledge_chunks ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, base_id VARCHAR(64) NOT NULL, document_id VARCHAR(64) NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE knowledge_documents ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, base_id VARCHAR(64) NOT NULL, filename VARCHAR(240) NOT NULL, content BLOB NOT NULL, status VARCHAR(24) NOT NULL, error TEXT NOT NULL, pages INTEGER NOT NULL, owner VARCHAR(64) NOT NULL, lease_until FLOAT NOT NULL, created FLOAT NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE vector_chunks ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, base_id VARCHAR(64) NOT NULL, document_id VARCHAR(64) NOT NULL, ordinal INTEGER NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE vector_files ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, base_id VARCHAR(64) NOT NULL, filename VARCHAR(240) NOT NULL, content BLOB NOT NULL, status VARCHAR(24) NOT NULL, error TEXT NOT NULL, index_key VARCHAR(64) NOT NULL, pages INTEGER NOT NULL, owner VARCHAR(64) NOT NULL, lease_until FLOAT NOT NULL, created FLOAT NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE vector_resources ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL, config JSON NOT NULL, dimensions INTEGER NOT NULL, PRIMARY KEY (id) )',
    'CREATE TABLE vector_segments ( id VARCHAR(64) NOT NULL, tenant_id VARCHAR(64) NOT NULL, resource_id VARCHAR(64) NOT NULL, document_id VARCHAR(64) NOT NULL, next_cleanup FLOAT NOT NULL, PRIMARY KEY (id) )',
    'CREATE INDEX ix_knowledge_bases_tenant_id ON knowledge_bases (tenant_id)',
    'CREATE INDEX ix_knowledge_documents_base_id ON knowledge_documents (base_id)',
    'CREATE INDEX ix_vector_segments_resource_id ON vector_segments (resource_id)',
]


def database_with(path, statements, rows=True):
    url = legacy_database(path)
    engine = create_engine(url)
    with engine.begin() as conn:
        for statement in statements: conn.execute(text(statement))
        if rows:
            conn.execute(text("INSERT INTO knowledge_bases VALUES ('kb-old','local','Handbook')"))
            conn.execute(text("INSERT INTO knowledge_documents VALUES ('doc-old','local','kb-old','policy.pdf',x'25504446','ready','',3,'',0,0)"))
    engine.dispose()
    return url


def test_a_database_from_before_the_retirement_is_adopted_and_keeps_its_rows(tmp_path, caplog):
    """The first real local database refused to start: its retired tables were reported
    as unexpected. Relay's own retired tables are recognised and left exactly as they are."""
    import logging
    url = database_with(tmp_path / 'old.db', RETIRED_DDL)
    with caplog.at_level(logging.INFO, logger='relay.journal'):
        store = Store(url, Fernet.generate_key())
    with store.engine.begin() as conn:
        assert schema.current_revision(conn) == schema.head_revision()
        assert conn.execute(text("SELECT name FROM knowledge_bases")).scalar() == 'Handbook'
        assert conn.execute(text("SELECT filename FROM knowledge_documents")).scalar() == 'policy.pdf'
        assert set(schema.RETIRED_TABLES) <= set(inspect(conn).get_table_names())
    assert [w['name'] for w in store.workflows('local')] == ['Kept']
    kept = [json.loads(r.message) for r in caplog.records if 'retired_tables_kept' in r.message]
    assert kept and kept[0]['reason_code'].split(',') == sorted(schema.RETIRED_TABLES)


def test_a_retired_name_with_a_different_shape_is_still_refused(tmp_path):
    url = database_with(tmp_path / 'impostor.db',
                        ['CREATE TABLE knowledge_bases ( id VARCHAR(64) NOT NULL, secret TEXT, PRIMARY KEY (id) )'], rows=False)
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    assert "table knowledge_bases has a retired Relay table's name but columns ['id', 'secret']" in str(exc.value)


def test_an_unknown_table_is_still_refused_even_beside_retired_ones(tmp_path):
    url = database_with(tmp_path / 'mixed.db', [*RETIRED_DDL, 'CREATE TABLE someone_elses (id INTEGER PRIMARY KEY)'])
    with pytest.raises(schema.SchemaStateError) as exc:
        Store(url, Fernet.generate_key())
    message = str(exc.value)
    assert 'unexpected table someone_elses' in message
    assert not any(f'unexpected table {name}' in message for name in schema.RETIRED_TABLES)


def test_retired_table_definitions_do_not_overlap_live_tables():
    assert not set(schema.RETIRED_TABLES) & set(schema.target_metadata.tables)
