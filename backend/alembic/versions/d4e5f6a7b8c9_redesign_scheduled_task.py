"""redesign scheduled task

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-03-29 10:40:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade():
    # Drop old scheduled_task table
    op.drop_table('scheduled_task')

    # Create new scheduled_task table
    op.create_table('scheduled_task',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('workspace_id', sa.BigInteger(), nullable=False),
        sa.Column('target_session_id', sa.BigInteger(), nullable=False),
        sa.Column('task_name', sa.String(length=200), nullable=False),
        sa.Column('task_description', sa.Text(), nullable=False),
        sa.Column('schedule_type', sa.Enum('once', 'daily', 'interval'), nullable=False),
        sa.Column('schedule_config', sa.JSON(), nullable=False),
        sa.Column('cron_expr', sa.String(length=100), nullable=False),
        sa.Column('next_run_at', sa.DateTime(), nullable=True),
        sa.Column('status', sa.Enum('active', 'paused', 'completed', 'deleted'), nullable=False, server_default='active'),
        sa.Column('source', sa.Enum('ui', 'skill', 'api'), nullable=False, server_default='ui'),
        sa.Column('trigger_token', sa.String(length=64), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('last_run_at', sa.DateTime(), nullable=True),
        sa.Column('last_run_status', sa.Enum('success', 'failed'), nullable=True),
        sa.Column('run_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trigger_token')
    )
    op.create_index(op.f('ix_scheduled_task_workspace_id'), 'scheduled_task', ['workspace_id'], unique=False)

    # Create scheduled_task_log table
    op.create_table('scheduled_task_log',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('task_id', sa.BigInteger(), nullable=False),
        sa.Column('triggered_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.Enum('success', 'failed'), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['task_id'], ['scheduled_task.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_scheduled_task_log_task_id'), 'scheduled_task_log', ['task_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_scheduled_task_log_task_id'), table_name='scheduled_task_log')
    op.drop_table('scheduled_task_log')
    op.drop_index(op.f('ix_scheduled_task_workspace_id'), table_name='scheduled_task')
    op.drop_table('scheduled_task')
