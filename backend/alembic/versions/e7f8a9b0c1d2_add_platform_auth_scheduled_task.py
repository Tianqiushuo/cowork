"""add platform_auth_encrypted to scheduled_task

Revision ID: e7f8a9b0c1d2
Revises: d4e5f6a7b8c9
Create Date: 2026-04-02

"""
from alembic import op
import sqlalchemy as sa


revision = "e7f8a9b0c1d2"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "scheduled_task",
        sa.Column("platform_auth_encrypted", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("scheduled_task", "platform_auth_encrypted")
