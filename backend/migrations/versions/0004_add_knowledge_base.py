"""Add the AI Copilot knowledge base tables (additive only).

Revision ID: 0004_add_knowledge_base
Revises: 0003_add_assessment_columns
Create Date: 2026-12-17

Creates knowledge_documents and knowledge_chunks if they do not exist. Nothing existing is altered or
dropped. Idempotent: 0001 builds tables from the current models, so on a fresh database they already exist.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "0004_add_knowledge_base"
down_revision: Union[str, Sequence[str], None] = "0003_add_assessment_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    if context.is_offline_mode():
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()
    if "knowledge_documents" not in existing:
        op.create_table(
            "knowledge_documents",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("title", sa.String(300), nullable=False),
            sa.Column("filename", sa.String(300), nullable=False),
            sa.Column("content_hash", sa.String(64), nullable=False),
            sa.Column("source_url", sa.String(600), nullable=True),
            sa.Column("licence_note", sa.String(300), nullable=True),
            sa.Column("page_count", sa.Integer, nullable=False, server_default="0"),
            sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
            sa.Column("uploaded_by", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_knowledge_documents_content_hash", "knowledge_documents", ["content_hash"], unique=True)
    if "knowledge_chunks" not in existing:
        op.create_table(
            "knowledge_chunks",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("document_id", sa.String(36), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("chunk_index", sa.Integer, nullable=False),
            sa.Column("page_start", sa.Integer, nullable=False, server_default="1"),
            sa.Column("page_end", sa.Integer, nullable=False, server_default="1"),
            sa.Column("text", sa.Text, nullable=False),
            sa.Column("embedding", sa.LargeBinary, nullable=False),
            sa.Column("embedding_model", sa.String(200), nullable=False),
        )
        op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])


def downgrade() -> None:
    # Deliberately non-destructive: the knowledge base may hold work that cannot be regenerated cheaply.
    pass
