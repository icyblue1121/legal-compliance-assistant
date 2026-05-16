"""Add query archive state

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "queries",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column("queries", sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.create_index("ix_queries_is_archived", "queries", ["is_archived"])


def downgrade():
    op.drop_index("ix_queries_is_archived", table_name="queries")
    op.drop_column("queries", "archived_at")
    op.drop_column("queries", "is_archived")
