"""plaza_template wecom IM filter flags

Revision ID: g9f0a1b2c3d4
Revises: f8e9a0b1c2d3
Create Date: 2026-04-03

"""
from alembic import op
import sqlalchemy as sa


revision = "g9f0a1b2c3d4"
down_revision = "f8e9a0b1c2d3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "plaza_template",
        sa.Column(
            "wecom_filter_tool_messages",
            sa.Boolean(),
            nullable=False,
            server_default="1",
        ),
    )
    op.add_column(
        "plaza_template",
        sa.Column(
            "wecom_filter_thinking",
            sa.Boolean(),
            nullable=False,
            server_default="1",
        ),
    )


def downgrade():
    op.drop_column("plaza_template", "wecom_filter_thinking")
    op.drop_column("plaza_template", "wecom_filter_tool_messages")
