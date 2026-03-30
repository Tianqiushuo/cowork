"""add unique constraint on user.email

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-03-28

"""
from alembic import op

revision = 'b2c3d4e5f6a7'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint('uq_user_email', 'user', ['email'])


def downgrade():
    op.drop_constraint('uq_user_email', 'user', type_='unique')
