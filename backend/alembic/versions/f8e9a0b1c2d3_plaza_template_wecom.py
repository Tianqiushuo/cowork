"""plaza_template wecom gateway columns

Revision ID: f8e9a0b1c2d3
Revises: e7f8a9b0c1d2
Create Date: 2026-04-02

"""
from alembic import op
import sqlalchemy as sa


revision = "f8e9a0b1c2d3"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "plaza_template",
        sa.Column("wecom_bot_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "plaza_template",
        sa.Column("wecom_secret_encrypted", sa.Text(), nullable=True),
    )
    op.add_column(
        "plaza_template",
        sa.Column(
            "wecom_gateway_copaw_agent_id",
            sa.String(length=128),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("plaza_template", "wecom_gateway_copaw_agent_id")
    op.drop_column("plaza_template", "wecom_secret_encrypted")
    op.drop_column("plaza_template", "wecom_bot_id")
