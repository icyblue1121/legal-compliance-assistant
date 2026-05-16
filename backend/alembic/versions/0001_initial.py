"""Initial schema

Revision ID: 0001
Revises:
Create Date: 2026-04-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text),
        sa.Column("risk_threshold", sa.Integer, nullable=False, server_default="75"),
        sa.Column("risk_keywords", postgresql.ARRAY(sa.Text)),
        sa.Column("alert_emails", postgresql.ARRAY(sa.Text)),
        sa.Column("is_archived", sa.Boolean, server_default="false"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "queries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id")),
        sa.Column("input_text", sa.Text),
        sa.Column("file_paths", postgresql.ARRAY(sa.Text)),
        sa.Column("ai_response", postgresql.JSONB),
        sa.Column("risk_score", sa.Integer),
        sa.Column("risk_level", sa.String(10)),
        sa.Column("keyword_triggered", sa.Boolean, server_default="false"),
        sa.Column("triggered_keywords", postgresql.ARRAY(sa.Text)),
        sa.Column("requires_review", sa.Boolean, server_default="false"),
        sa.Column("is_archived", sa.Boolean, server_default="false"),
        sa.Column("archived_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("human_notes", postgresql.JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", sa.String(20), server_default="'pending'"),
        sa.Column("reviewed_by", sa.String(100)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True)),
    )
    op.create_index("ix_queries_project_id", "queries", ["project_id"])
    op.create_index("ix_queries_created_at", "queries", ["created_at"])
    op.create_index("ix_queries_requires_review", "queries", ["requires_review"])
    op.create_index("ix_queries_is_archived", "queries", ["is_archived"])

    op.create_table(
        "knowledge_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id")),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("file_type", sa.String(20)),
        sa.Column("file_size", sa.BigInteger),
        sa.Column("storage_path", sa.Text, nullable=False),
        sa.Column("chunk_count", sa.Integer, server_default="0"),
        sa.Column("status", sa.String(20), server_default="'pending'"),
        sa.Column("error_message", sa.Text),
        sa.Column("uploaded_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
        sa.Column("indexed_at", sa.TIMESTAMP(timezone=True)),
    )

    op.create_table(
        "system_config",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", sa.Text),
        sa.Column("is_secret", sa.Boolean, server_default="false"),
        sa.Column("updated_by", sa.String(100)),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "global_keywords",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("keyword", sa.String(200), nullable=False, unique=True),
        sa.Column("category", sa.String(50)),
        sa.Column("created_by", sa.String(100)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "admins",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("username", sa.String(100), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), server_default="'reviewer'"),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("last_login_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("admins")
    op.drop_table("global_keywords")
    op.drop_table("system_config")
    op.drop_table("knowledge_files")
    op.drop_table("queries")
    op.drop_table("projects")
