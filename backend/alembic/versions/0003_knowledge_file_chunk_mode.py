"""Add per-file knowledge chunk mode

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("knowledge_files", sa.Column("chunk_mode", sa.String(20), nullable=True))
    op.add_column(
        "knowledge_files",
        sa.Column("chunk_params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade():
    op.drop_column("knowledge_files", "chunk_params")
    op.drop_column("knowledge_files", "chunk_mode")
