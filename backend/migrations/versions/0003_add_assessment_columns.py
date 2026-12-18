"""Add the AI-assessment / human-override columns to reports.

Revision ID: 0003_add_assessment_columns
Revises: 0002_add_google_id_and_claim_token
Create Date: 2026-12-16

These eight columns were originally added only by an ad-hoc SQLite ``ALTER`` in
``init_db``. A database created before they existed (SQLite or PostgreSQL) therefore never
received them through Alembic. This migration is idempotent: columns that already exist
(fresh databases, or SQLite databases patched by ``init_db``) are left alone.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "0003_add_assessment_columns"
down_revision: Union[str, Sequence[str], None] = "0002_add_google_id_and_claim_token"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEVERITY_VALUES = ("LOW", "MODERATE", "HIGH", "CRITICAL")   # SQLAlchemy stores enum *names*


def _existing() -> set[str]:
    if context.is_offline_mode():          # --sql mode cannot inspect: emit the legacy-state DDL
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("reports")}


def _severity_type():
    """Reuse the existing PostgreSQL enum type; plain VARCHAR elsewhere (as init_db does on SQLite)."""
    if op.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.ENUM(*SEVERITY_VALUES, name="severitylevel", create_type=False)
    return sa.String(length=20)


def upgrade() -> None:
    present = _existing()
    postgres = op.get_bind().dialect.name == "postgresql"
    columns = [
        ("assessment_status", sa.Column("assessment_status", sa.String(50), nullable=True, server_default="PENDING")),
        ("ai_model_name", sa.Column("ai_model_name", sa.String(100), nullable=True)),
        ("ai_assessed_at", sa.Column("ai_assessed_at", sa.DateTime(timezone=True), nullable=True)),
        ("original_severity", sa.Column("original_severity", _severity_type(), nullable=True)),
        ("original_priority_score", sa.Column("original_priority_score", sa.Float(), nullable=True)),
        ("override_reason", sa.Column("override_reason", sa.Text(), nullable=True)),
        ("override_by_id", sa.Column("override_by_id", sa.String(36), nullable=True)),
        ("override_at", sa.Column("override_at", sa.DateTime(timezone=True), nullable=True)),
    ]
    for name, column in columns:
        if name not in present:
            op.add_column("reports", column)
    # SQLite cannot add a foreign key to an existing table in place; PostgreSQL can.
    if postgres and "override_by_id" not in present:
        op.create_foreign_key("fk_reports_override_by_id_users", "reports", "users", ["override_by_id"], ["id"])


def downgrade() -> None:
    # Dropping data-bearing columns is intentionally not automated.
    pass
