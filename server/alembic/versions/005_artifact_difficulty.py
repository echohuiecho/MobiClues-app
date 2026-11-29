"""Give each artifact a difficulty.

Revision ID: 005
Revises: 004
Create Date: 2026-11-22

A fresh database already has difficulty, because revision 001 builds the
tables from the current models. Older databases gain the column, and every
existing artifact becomes hard, which is the heritage corpus it already holds.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "artifacts" not in inspect(bind).get_table_names():
        return
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_artifacts"'))
    columns = {column["name"] for column in inspect(bind).get_columns("artifacts")}
    if "difficulty" in columns:
        return
    op.add_column(
        "artifacts",
        sa.Column("difficulty", sa.String(8), nullable=False, server_default="hard"),
    )


def downgrade() -> None:
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_artifacts"'))
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_column("difficulty")
