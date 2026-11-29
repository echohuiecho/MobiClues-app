"""Roles for accounts, and draft columns for artifacts.

Revision ID: 002
Revises: 001
Create Date: 2026-11-22

A fresh database already has these columns, because revision 001 builds the
tables from the current models. This revision adds them only when missing.

The check constraints stay in the model, so a new database gets them from
create_all. They are not added here. Rebuilding users or artifacts to attach
a check fails while other tables still point at those rows, and a failed
rebuild leaves _alembic_tmp_* behind.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def _names(table: str) -> set[str]:
    return {column["name"] for column in inspect(op.get_bind()).get_columns(table)}


def _drop_leftover(table: str) -> None:
    op.execute(sa.text(f'DROP TABLE IF EXISTS "_alembic_tmp_{table}"'))


def upgrade() -> None:
    _drop_leftover("users")
    _drop_leftover("artifacts")
    if "role" not in _names("users"):
        op.add_column(
            "users",
            sa.Column("role", sa.String(16), nullable=False, server_default="user"),
        )
    artifacts = _names("artifacts")
    if "status" not in artifacts:
        op.add_column(
            "artifacts",
            sa.Column("status", sa.String(16), nullable=False, server_default="published"),
        )
    if "created_by" not in artifacts:
        # SQLite cannot add a foreign key with ALTER TABLE. New databases get
        # the key from create_all. This column is still the creating user's id.
        op.add_column("artifacts", sa.Column("created_by", sa.String(36), nullable=True))
    if "created_at" not in artifacts:
        op.add_column(
            "artifacts",
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "image_prompt" not in artifacts:
        op.add_column("artifacts", sa.Column("image_prompt", sa.Text(), nullable=True))


def downgrade() -> None:
    _drop_leftover("users")
    _drop_leftover("artifacts")
    artifacts = _names("artifacts")
    for name in ("image_prompt", "created_at", "created_by", "status"):
        if name in artifacts:
            op.drop_column("artifacts", name)
    if "role" in _names("users"):
        op.drop_column("users", "role")
