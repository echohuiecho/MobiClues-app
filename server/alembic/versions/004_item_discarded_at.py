"""Mark inventory items as permanently discarded.

Revision ID: 004
Revises: 003
Create Date: 2026-11-22

A fresh database already has discarded_at, because revision 001 builds the
tables from the current models. This revision only adds the column on older
databases.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "items" not in inspect(bind).get_table_names():
        return
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_items"'))
    columns = {column["name"] for column in inspect(bind).get_columns("items")}
    if "discarded_at" in columns:
        return
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_items"'))
    with op.batch_alter_table("items") as batch:
        batch.drop_column("discarded_at")
