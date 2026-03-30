"""add channel_enabled to session

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-03-29 07:16:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    # 添加 channel_enabled 字段，默认值为 True
    op.add_column('session', sa.Column('channel_enabled', sa.Boolean(), nullable=False, server_default='1'))


def downgrade():
    # 删除 channel_enabled 字段
    op.drop_column('session', 'channel_enabled')
