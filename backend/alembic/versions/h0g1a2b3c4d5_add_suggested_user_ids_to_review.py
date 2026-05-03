"""add suggested_user_ids to template_review

Revision ID: h0g1a2b3c4d5
Revises: g9f0a1b2c3d4
Create Date: 2026-05-03

"""
from alembic import op
import sqlalchemy as sa

revision = "h0g1a2b3c4d5"
down_revision = "g9f0a1b2c3d4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "template_review",
        sa.Column("suggested_user_ids", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("template_review", "suggested_user_ids")
