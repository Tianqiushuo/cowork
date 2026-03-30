"""add chat_model to model_provider

Revision ID: a1b2c3d4e5f6
Revises: 14d49404403b
Create Date: 2026-03-27

"""
from alembic import op
import sqlalchemy as sa

revision = 'a1b2c3d4e5f6'
down_revision = '4e1737fd0332'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('model_provider',
        sa.Column('chat_model', sa.String(50), nullable=False,
                  server_default='OpenAIChatModel'))


def downgrade():
    op.drop_column('model_provider', 'chat_model')
