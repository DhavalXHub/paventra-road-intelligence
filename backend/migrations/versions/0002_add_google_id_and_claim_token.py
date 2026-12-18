"""Add google_id to users and claim_token to reports.

Revision ID: 0002_add_google_id_and_claim_token
Revises: 0001_initial
Create Date: 2026-10-25

Idempotent: 0001 builds tables from the *current* models, so on a fresh database these
columns already exist. Each change is guarded by an inspection of the live schema (instead
of swallowing exceptions, which aborts the transaction on PostgreSQL and hides real errors).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "0002_add_google_id_and_claim_token"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    if context.is_offline_mode():          # --sql mode cannot inspect: emit the legacy-state DDL
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "google_id" not in _columns("users"):
        op.add_column("users", sa.Column("google_id", sa.String(length=128), nullable=True))
    if "ix_users_google_id" not in _indexes("users"):
        op.create_index(op.f("ix_users_google_id"), "users", ["google_id"], unique=True)

    if "claim_token" not in _columns("reports"):
        op.add_column("reports", sa.Column("claim_token", sa.String(length=64), nullable=True))
    if "ix_reports_claim_token" not in _indexes("reports"):
        op.create_index(op.f("ix_reports_claim_token"), "reports", ["claim_token"], unique=False)


def downgrade() -> None:
    if "ix_reports_claim_token" in _indexes("reports"):
        op.drop_index(op.f("ix_reports_claim_token"), table_name="reports")
    if "claim_token" in _columns("reports"):
        with op.batch_alter_table("reports") as batch:
            batch.drop_column("claim_token")

    if "ix_users_google_id" in _indexes("users"):
        op.drop_index(op.f("ix_users_google_id"), table_name="users")
    if "google_id" in _columns("users"):
        with op.batch_alter_table("users") as batch:
            batch.drop_column("google_id")
