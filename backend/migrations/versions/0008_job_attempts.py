"""Count the claims of a job, copy its tenant to it, and add the fair-queue table

Revision ID: 0008_job_attempts
Revises: 0007_action_result_digest
Create Date: 2026-12-26

`attempts` lets the claim stop a run that kills its worker every time (DEF-04). `tenant_id` and
`scheduler_tenants` are for the fair pick of card W15: nothing reads them yet. A job whose run is
gone (DEF-07) keeps a NULL tenant. `attempts` has a server default, so an API of the previous
release can still queue runs. The downgrade drops the table, the index and both columns; the jobs
stay. Spec: docs/specs/concurrency.md section 2.3.
"""
from alembic import op
import sqlalchemy as sa


revision = '0008_job_attempts'
down_revision = '0007_action_result_digest'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('execution_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('tenant_id', sa.String(64), nullable=True))
        batch_op.create_index('ix_execution_jobs_queue', ['status', 'created'], unique=False)
    op.execute('UPDATE execution_jobs SET tenant_id = (SELECT runs.tenant_id FROM runs WHERE runs.id = execution_jobs.run_id)')
    op.create_table(
        'scheduler_tenants',
        sa.Column('tenant_id', sa.String(64), primary_key=True),
        sa.Column('last_served_at', sa.Float(), nullable=False, server_default='0'),
        sa.Column('max_concurrent_runs', sa.Integer(), nullable=True),
    )


def downgrade():
    op.drop_table('scheduler_tenants')
    with op.batch_alter_table('execution_jobs', schema=None) as batch_op:
        batch_op.drop_index('ix_execution_jobs_queue')
        batch_op.drop_column('tenant_id')
        batch_op.drop_column('attempts')
