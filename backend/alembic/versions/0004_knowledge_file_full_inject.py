"""Add full_inject flag for checklist knowledge files

Revision ID: 0004
Revises: 0003
Create Date: 2026-06-22
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "knowledge_files",
        sa.Column("full_inject", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade():
    op.drop_column("knowledge_files", "full_inject")
